# Har brand + style_no kitni sites pe hai (har competitor + brand ka sirf latest snapshot)
# Portable SQL (SQLite + PostgreSQL): koi DB-specific function nahi, grouping Python mein.
from sqlalchemy import text

# Latest = competitor + brand + category ka max scraped_at: BELLA+CANVAS ya Hoodies ka run doosre ka latest nahi chhupata
LATEST_QUERY = """
SELECT DISTINCT p.brand, p.style_no, p.competitor_id
FROM competitor_price_history p
JOIN (SELECT competitor_id, brand, COALESCE(category, 'T-Shirt') AS category, MAX(scraped_at) AS latest_at
      FROM competitor_price_history GROUP BY competitor_id, brand, COALESCE(category, 'T-Shirt')) l
  ON p.competitor_id = l.competitor_id AND p.brand = l.brand AND COALESCE(p.category, 'T-Shirt') = l.category
     AND p.scraped_at = l.latest_at
"""


def coverage(con):
    """[(brand, style, sites, 'COMP001,COMP002')] latest snapshots se. con = SQLAlchemy connection."""
    found = {}
    for brand, style, cid in con.execute(text(LATEST_QUERY)):
        found.setdefault((brand, style), set()).add(cid)
    rows = [(b, s, len(c), ",".join(sorted(c))) for (b, s), c in found.items()]
    return sorted(rows, key=lambda r: (r[0], -r[2], r[1]))      # brand, sites zyada pehle, style


if __name__ == "__main__":
    from app.db import engine
    with engine.connect() as con:
        for brand, style, sites, comps in coverage(con):
            print(f"{brand:13} {style:10} {sites} sites  {comps}")
