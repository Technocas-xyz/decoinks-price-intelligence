"""
Scraped listing ko simple Gildan table mein badalta hai.

Step by step:
1. Har variant ka color dekho -> 'White' ya 'Colored'.
2. Same (color_group, size) ke variants ko group karo.
   Colored mein 50 colors ho sakte hain — hum unka sabse ZYADA price lete hain
   (safe side; agar kuch colors sasta hai to bhi colored price ek hi rahe).
3. Har group ki single price ki row banao (tier_type='single', tier_min=1).
4. Har bulk tier ki row banao:
   - tier ke paas apna price ho to wo use karo
   - sirf % off ho to single price pe lagao
"""
from decimal import Decimal

from app.db import GildanPrice
from app.normalize import norm_size
from app.pricing import discount_percent

WHITE_NAMES = {"white"}   # "Heather White"/"Off White" ko Colored maana — business confirm kare


def color_group(color_raw):
    return "White" if (color_raw or "").strip().lower() in WHITE_NAMES else "Colored"


def build_rows(run_id, platform, style, item):
    # step 1-2: (group, size) -> highest single price
    groups = {}
    for v in item.variants:
        price = v.sale_price or v.regular_price
        if not price or not v.size_raw:
            continue
        key = (color_group(v.color_raw), norm_size(v.size_raw))
        price = Decimal(str(price)) / v.pack_size
        groups[key] = max(groups.get(key, price), price)

    rows = []
    for (group, size), single in groups.items():
        single = single.quantize(Decimal("0.01"))
        # step 3: single piece price
        rows.append(GildanPrice(run_id=run_id, platform=platform, style=style,
                                color_group=group, size=size, tier_type="single",
                                tier_min=1, price=single, discount_pct=0, url=item.url))
        # step 4: bulk tiers
        for t in item.tiers:
            if t.get("color_group") not in (None, group) or t.get("size") not in (None, size):
                continue   # tier kisi aur color/size ke liye hai
            if t.get("tier_unit_price"):
                price = Decimal(str(t["tier_unit_price"]))
            elif t.get("percent_off"):
                price = (single * (1 - Decimal(str(t["percent_off"])) / 100)).quantize(Decimal("0.01"))
            else:
                price = None   # rule pata hai, price nahi (e.g. cart-value $99) -> null
            rows.append(GildanPrice(
                run_id=run_id, platform=platform, style=style, color_group=group, size=size,
                tier_type=t["threshold_type"], tier_min=t["min_threshold"],
                tier_max=t.get("max_threshold"), price=price,
                discount_pct=discount_percent(single, price) if price else None, url=item.url))
    return rows
