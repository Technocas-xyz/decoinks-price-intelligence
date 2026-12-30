"""
One-time: competitor_price_history ki category theek karo (Phase 12 se pehle sab rows "T-Shirt" backfill hui thi, isliye Gildan 2400 /
5400 / 8400 / 64400 jaise long-sleeve styles purani rows mein T-Shirt bolte hain).

  python reclassify_categories.py                       # dry-run: kya badlega + EVIDENCE + CONFLICT list
  python reclassify_categories.py --apply               # UPDATE (sirf category column; price / baaki kuch nahi)
  python reclassify_categories.py --ss-file data/SS_Activewear_Full_Data.xlsx   # S&S product Name bhi evidence

Faisla SIRF product title / name se (normalize.classify_category), kisi row ki category copy NAHI hoti:
  - competitor rows: product_url ka AAKHRI hissa (product slug, e.g. "18000-heavy-blend-crewneck-sweatshirt"). Folder
    ("/hoodies-sweatshirts/", "/long-sleeve-t-shirts/") category page hai, product ka title nahi: use nahi karte.
  - S&S: export ka product Name (--ss-file).
  - Slug / naam mein koi category keyword (ya tee / t-shirt) na ho to wo evidence nahi (Jiffy "gildan-G180.html").
Saare evidence ek hi category kahen tabhi move; alag alag kahen (ek LS, doosra T-Shirt) to move NAHI, CONFLICT list mein.
Exception: S&S naam saaf category kahe (e.g. Long Sleeve) aur jo competitors alag kahen wo sirf generic "tee / t-shirt" slug hon
(koi sleeve word nahi, e.g. "tultex-214ls-...-tee") to S&S jeetta hai. "short sleeve tee" generic nahi: tab bhi CONFLICT.
SQLite + PostgreSQL dono (portable SQLAlchemy).
"""
import argparse
import re
from collections import Counter
from urllib.parse import unquote, urlparse

from sqlalchemy import func, select, update

from app import config
from app.db import CompetitorPriceHistory as P, describe_db, engine, init_db
from app.normalize import _words, classify_category

TEE = "T-Shirt"
NAMES = {c["id"]: c["name"] for c in config.competitors(enabled_only=False)}
TEE_WORDS = re.compile(r"\b(?:t shirts?|tshirts?|tees?)\b")
SLEEVE_WORDS = re.compile(r"sleeve|\bslv\b|\bsleeveless\b")     # "short sleeve tee" = T-Shirt ka asli saboot (generic tee nahi)


def slug_text(url):
    """product_url ka aakhri path hissa (product slug) as title text: '/t-shirts/x/gildan/2400-ultra-cotton-long-sleeve' -> '2400 ultra ...'."""
    if not url:
        return ""
    last = unquote(urlparse(url).path.rstrip("/").rsplit("/", 1)[-1])
    return re.sub(r"\.html?$", "", last).replace("-", " ").replace("_", " ")


def title_category(text):
    """Title / naam -> category, sirf jab saboot ho: koi category keyword, ya T-Shirt ke liye tee / t-shirt word. Warna None."""
    if not (text or "").strip():
        return None
    cat, _ = classify_category(text)
    if cat is None:
        return None                                    # polo / pants ... (skip wale): category ka saboot nahi
    if cat == TEE and not TEE_WORDS.search(_words(text)):
        return None                                    # "gildan g180": kuch pata nahi (default T-Shirt saboot nahi)
    return cat


def ss_names(path):
    """S&S export -> {(brand, STYLE): product Name} (import ke brand / style rules se)."""
    import import_ss_excel as imp
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        cats = imp.categories(wb)
        idx, rows = imp.sheet_rows(wb, imp.SKU_SHEET, ["Brand", "Style", "Name"])
        out, seen = {}, set()
        for r in rows:
            key = (imp.cell(r, idx["Brand"]), imp.cell(r, idx["Style"]))
            if key in seen or not key[1]:
                continue
            seen.add(key)
            name = imp.cell(r, idx["Name"])
            brand, _, style = imp.style_decision(*key, name, cats, tuple(config.categories()))
            if brand and style:
                out[(brand, style.upper())] = name
        return out
    finally:
        wb.close()


def evidence(conn, ss=None):
    """{(brand, STYLE): [(source, category, text)]}: har competitor ka product slug + S&S naam (jahan saboot ho)."""
    out = {}
    q = select(P.competitor_id, P.brand, func.upper(P.style_no), P.product_url).distinct()
    for cid, brand, style, url in conn.execute(q):
        text = slug_text(url)
        cat = title_category(text)
        if cat:
            out.setdefault((brand, style), set()).add((NAMES.get(cid, cid), cat, text))
    for key, name in (ss or {}).items():
        cat = title_category(name)
        if cat:
            out.setdefault(key, set()).add(("S&S name", cat, name))
    return {k: sorted(v) for k, v in out.items()}


def describe(items):
    """Evidence ek line mein: "Blank Apparel:Long Sleeve; ShirtSpace:Long Sleeve; S&S name:'Ultra Cotton Long Sleeve T-Shirt'"."""
    counts = Counter((src, cat) for src, cat, _ in items if src != "S&S name")
    parts = [f"{src}:{cat}" + (f" x{n}" if n > 1 else "") for (src, cat), n in sorted(counts.items())]
    parts += [f"S&S name:'{text}'" for src, _, text in items if src == "S&S name"]
    return "; ".join(parts)


def decide(conn, ss=None):
    """({(brand, STYLE): (category, evidence)} jahan saare sources ek category kahen, {(brand, STYLE): evidence} CONFLICT)."""
    decided, conflicts = {}, {}
    for key, items in evidence(conn, ss).items():
        cats = {cat for _, cat, _ in items}
        if len(cats) == 1:
            decided[key] = (cats.pop(), items)
            continue
        ss_cats = {cat for src, cat, _ in items if src == "S&S name"}
        if len(ss_cats) == 1:                          # S&S naam saaf category kahe aur baaki sirf generic "tee" hon -> S&S jeete
            want = next(iter(ss_cats))
            others = [(cat, text) for src, cat, text in items if src != "S&S name" and cat != want]
            if all(cat == TEE and not SLEEVE_WORDS.search(_words(text)) for cat, text in others):
                decided[key] = (want, items)
                continue
        conflicts[key] = items
    return decided, conflicts


def changes(conn, decided):
    """[(brand, style_no, from_category, to_category, rows, evidence)] jo badlenge (NULL = T-Shirt ginte hain)."""
    counts = Counter()
    for brand, style, cat, n in conn.execute(changes_query()):
        counts[(brand, style, cat or TEE)] += n          # NULL + "T-Shirt" ek group (Python mein, SQL mein coalesce nahi)
    out = []
    for (brand, style, cat), n in counts.items():
        want = decided.get((brand, style.upper()))
        if want and want[0] != cat:
            out.append((brand, style, cat, want[0], n, describe(want[1])))
    return sorted(out)


def changes_query():
    """(brand, style_no, category, rows) raw category pe GROUP BY: Postgres GroupingError nahi (coalesce ke do bind params wala masla)."""
    return select(P.brand, P.style_no, P.category, func.count()).group_by(P.brand, P.style_no, P.category)


def apply_changes(conn, todo):
    """Sirf category UPDATE (price / quantity / scraped_at nahi chhedte)."""
    total = 0
    for brand, style, old, new, *_ in todo:
        cond = [P.brand == brand, P.style_no == style]
        cond.append(P.category.is_(None) | (P.category == TEE) if old == TEE else P.category == old)
        total += conn.execute(update(P).where(*cond).values(category=new)).rowcount
    return total


def run(apply=False, ss_file=None, eng=None, ss=None):
    """Returns (todo, updated, conflicts). ss = {(brand, STYLE): name} seedha (tests), warna ss_file se."""
    eng = eng or engine
    ss = ss if ss is not None else (ss_names(ss_file) if ss_file else None)
    with eng.begin() as conn:
        decided, conflicts = decide(conn, ss)
        todo = changes(conn, decided)
        updated = apply_changes(conn, todo) if apply else 0
    conflict_rows = sorted((brand, style, describe(items)) for (brand, style), items in conflicts.items())
    return todo, updated, conflict_rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="competitor_price_history: galat category wale styles theek karo (dry-run default)")
    ap.add_argument("--apply", action="store_true", help="sach mein UPDATE karo (warna sirf report)")
    ap.add_argument("--ss-file", help="S&S export xlsx (product Name bhi evidence)")
    args = ap.parse_args(argv)
    print(describe_db())
    if engine.dialect.name == "postgresql":
        print("REMINDER: Postgres pe --apply se pehle backup lo:  pg_dump -Fc -f before_reclassify.dump <db>")
    init_db()
    todo, updated, conflicts = run(args.apply, args.ss_file)
    print(f"\n{'brand':<24}{'style':<12}{'from':<13}{'to':<13}{'rows':>6}  evidence")
    for brand, style, old, new, n, ev in todo:
        print(f"{brand:<24}{style:<12}{old:<13}{new:<13}{n:>6}  {ev}")
    if conflicts:
        print(f"\nCONFLICT (move NAHI kiya, sources alag category kehte hain): {len(conflicts)}")
        for brand, style, ev in conflicts:
            print(f"  {brand:<24}{style:<12}{ev}")
    rows = sum(t[4] for t in todo)
    if args.apply:
        print(f"\nupdated {updated} rows ({len(todo)} style / category groups)")
    else:
        print(f"\nDRY-RUN: {rows} rows badlengi ({len(todo)} groups). Chalane ke liye: --apply")
    return todo, updated, conflicts


if __name__ == "__main__":
    main()
