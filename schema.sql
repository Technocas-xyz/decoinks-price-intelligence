-- Spec: COMPETITOR PRICE INTELLIGENCE (section 4) + duplicate-rokne wala unique key + indexes
CREATE TABLE IF NOT EXISTS competitor_price_history (
    id            BIGSERIAL PRIMARY KEY,
    competitor_id VARCHAR(50)   NOT NULL,
    brand         VARCHAR(100)  NOT NULL,
    style_no      VARCHAR(100)  NOT NULL,
    color         VARCHAR(100)  NOT NULL,
    size          VARCHAR(30)   NOT NULL,
    quantity      INTEGER       NOT NULL CHECK (quantity > 0),
    price         NUMERIC(12,2) NOT NULL CHECK (price >= 0),
    scraped_at    TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    product_url   TEXT,
    is_estimate   BOOLEAN       DEFAULT FALSE,
    cart_min      NUMERIC(12,2),
    category      TEXT,
    CONSTRAINT uq_snapshot UNIQUE (competitor_id, brand, style_no, color, size, quantity, scraped_at)
);
CREATE INDEX IF NOT EXISTS ix_cph_variant ON competitor_price_history (brand, style_no, color, size, quantity, scraped_at DESC);
CREATE INDEX IF NOT EXISTS ix_cph_competitor ON competitor_price_history (competitor_id);

-- Latest price per competitor (example query)
-- SELECT DISTINCT ON (competitor_id) competitor_id, price, scraped_at
-- FROM competitor_price_history
-- WHERE brand='Gildan' AND style_no='5000' AND color='Black' AND size='XL' AND quantity=1
-- ORDER BY competitor_id, scraped_at DESC;
