"""
Postgres GroupingError guard: GROUP BY ka har expression SELECT jaisa hi compile ho (coalesce(category, 'T-Shirt') ke liye alag
bind params nahi). Sirf SQL compile (postgresql dialect), koi DB nahi.
"""
import re

from sqlalchemy.dialects import postgresql

import reclassify_categories as rc
from app import api


def pg_sql(q):
    return str(q.compile(dialect=postgresql.dialect()))


def group_by_part(sql):
    return sql.split("GROUP BY", 1)[1]


def test_reclassify_changes_query_groups_on_raw_category():
    sql = pg_sql(rc.changes_query())
    assert "coalesce" not in sql.lower() and not re.search(r"%\(\w+\)s", sql)         # koi bind param nahi
    assert "competitor_price_history.category" in group_by_part(sql)


def test_api_latest_snapshots_group_by_matches_select():
    sql = pg_sql(api.latest_snapshots().element)                                         # subquery ka andar wala SELECT
    assert not re.search(r"%\(coalesce_\d+\)s", sql)                                     # 'T-Shirt' literal hai, bind param nahi
    expr = "coalesce(competitor_price_history.category, 'T-Shirt')"
    select_part, group = sql.split("GROUP BY", 1)
    assert expr in select_part and expr in group                                         # SELECT aur GROUP BY same text


def test_api_latest_snapshots_with_brand_filter_still_ok():
    sql = pg_sql(api.latest_snapshots("Gildan").element)
    assert "coalesce(competitor_price_history.category, 'T-Shirt')" in group_by_part(sql)
    assert not re.search(r"%\(coalesce_\d+\)s", sql)


def test_changes_merges_null_and_t_shirt_in_python(tmp_path):
    from datetime import datetime, timezone
    from decimal import Decimal
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db import Base, CompetitorPriceHistory as P
    eng = create_engine(f"sqlite:///{tmp_path / 'g.db'}", future=True)
    Base.metadata.create_all(eng)
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with sessionmaker(eng)() as s:
        for cid, cat in (("COMP001", None), ("COMP002", "T-Shirt"), ("COMP003", "Long Sleeve")):
            s.add(P(competitor_id=cid, brand="Gildan", style_no="2400", color="White", size="M", quantity=1,
                    price=Decimal("4"), scraped_at=at, product_url=None, category=cat))
        s.commit()
    with eng.connect() as conn:
        todo = rc.changes(conn, {("Gildan", "2400"): ("Long Sleeve", [("S&S name", "Long Sleeve", "Ultra Cotton Long Sleeve T-Shirt")])})
    assert todo == [("Gildan", "2400", "T-Shirt", "Long Sleeve", 2, "S&S name:'Ultra Cotton Long Sleeve T-Shirt'")]   # NULL + T-Shirt = 2
