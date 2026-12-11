"""Seed script for the Lucid SQL e-commerce DuckDB database.

Generates a reproducible relational e-commerce dataset with deliberate traps
for unconstrained text-to-SQL baselines:
- One-to-many fan-out joins (orders -> order_items, orders -> refunds)
- Both gross revenue (item-level) and net revenue (order-level after discounts)
- Similar column names across entities (order_date vs created_at vs refund_date,
  order_total vs line_total vs refund_amount)
"""

from __future__ import annotations

import datetime as dt
import random
from pathlib import Path

import duckdb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "lucid_ecommerce.duckdb"
SEED = 42

REGIONS_DATA = [
    (1, "North America", "United States", "USD"),
    (2, "Europe", "Germany", "EUR"),
    (3, "APAC", "Japan", "JPY"),
    (4, "LATAM", "Brazil", "BRL"),
    (5, "MEA", "UAE", "AED"),
]

PRODUCTS_CATALOG = [
    # Electronics
    ("Wireless Noise-Canceling Headphones", "Electronics", "Audio", 85.0, 199.0),
    ("Portable Bluetooth Speaker", "Electronics", "Audio", 32.0, 79.0),
    ("USB-C Studio Microphone", "Electronics", "Audio", 48.0, 119.0),
    ("4K Ultra-Wide Monitor", "Electronics", "Displays", 240.0, 499.0),
    ("Mechanical Tactile Keyboard", "Electronics", "Peripherals", 42.0, 129.0),
    ("Ergonomic Wireless Mouse", "Electronics", "Peripherals", 24.0, 69.0),
    ("Thunderbolt Dock Pro", "Electronics", "Accessories", 65.0, 159.0),
    ("Smartwatch Series X", "Electronics", "Wearables", 110.0, 279.0),
    ("Compact Action Camera", "Electronics", "Cameras", 95.0, 249.0),
    ("Fast GaN Charger 100W", "Electronics", "Accessories", 18.0, 49.0),
    ("NVMe External SSD 2TB", "Electronics", "Storage", 72.0, 169.0),
    ("Mesh Wi-Fi Router Pair", "Electronics", "Networking", 90.0, 219.0),
    # Apparel
    ("Merino Wool Crewneck", "Apparel", "Knitwear", 28.0, 88.0),
    ("Waterproof Commuter Jacket", "Apparel", "Outerwear", 54.0, 165.0),
    ("Stretch Chino Trousers", "Apparel", "Bottoms", 22.0, 74.0),
    ("Organic Cotton Oxford Shirt", "Apparel", "Tops", 19.0, 64.0),
    ("Lightweight Running Sneakers", "Apparel", "Footwear", 38.0, 118.0),
    ("Cashmere Travel Scarf", "Apparel", "Accessories", 26.0, 82.0),
    ("Packable Down Vest", "Apparel", "Outerwear", 40.0, 125.0),
    ("Athletic Performance Tee", "Apparel", "Tops", 11.0, 38.0),
    ("Leather Everyday Belt", "Apparel", "Accessories", 14.0, 48.0),
    ("Suede Chelsea Boots", "Apparel", "Footwear", 62.0, 185.0),
    ("Fleece Quarter-Zip Pullover", "Apparel", "Knitwear", 21.0, 68.0),
    ("Tailored Linen Blazer", "Apparel", "Outerwear", 66.0, 195.0),
    # Home
    ("Precision Pour-Over Kettle", "Home", "Kitchen", 28.0, 84.0),
    ("Cast Iron Dutch Oven", "Home", "Kitchen", 44.0, 139.0),
    ("HEPA Air Purifier", "Home", "Appliances", 68.0, 179.0),
    ("Linen Duvet Cover Set", "Home", "Bedding", 48.0, 145.0),
    ("Minimalist Desk Lamp", "Home", "Lighting", 25.0, 78.0),
    ("Ceramic Espresso Cup Set", "Home", "Kitchen", 12.0, 39.0),
    ("Weighted Knit Blanket", "Home", "Bedding", 39.0, 115.0),
    ("Bamboo Modular Organizer", "Home", "Storage", 15.0, 44.0),
    ("Smart Thermostat Hub", "Home", "Appliances", 64.0, 169.0),
    ("Handwoven Wool Area Rug", "Home", "Decor", 88.0, 245.0),
    ("Aromatherapy Diffuser", "Home", "Decor", 16.0, 49.0),
    ("Stainless French Press", "Home", "Kitchen", 18.0, 54.0),
    # Beauty
    ("Vitamin C Brightening Serum", "Beauty", "Skincare", 12.0, 52.0),
    ("Hydrating Barrier Cream", "Beauty", "Skincare", 14.0, 48.0),
    ("Botanical Cleansing Oil", "Beauty", "Skincare", 10.0, 36.0),
    ("Mineral Daily Sunscreen", "Beauty", "Skincare", 9.0, 34.0),
    ("Silk Pillowcase Duo", "Beauty", "Wellness", 20.0, 68.0),
    ("Ionic Hair Dryer", "Beauty", "Haircare", 46.0, 139.0),
    ("Keratin Repair Hair Mask", "Beauty", "Haircare", 11.0, 38.0),
    ("Cedarwood Eau de Parfum", "Beauty", "Fragrance", 24.0, 96.0),
    ("Peptide Eye Concentrate", "Beauty", "Skincare", 13.0, 54.0),
    ("Rose Quartz Facial Roller", "Beauty", "Tools", 7.0, 28.0),
    ("Overnight Lip Treatment", "Beauty", "Skincare", 6.0, 24.0),
    ("Exfoliating Body Polish", "Beauty", "Bodycare", 9.0, 32.0),
    # Sports
    ("Carbon Trail Running Poles", "Sports", "Outdoors", 38.0, 115.0),
    ("Insulated Titanium Flask", "Sports", "Hydration", 14.0, 42.0),
    ("Cork Alignment Yoga Mat", "Sports", "Fitness", 26.0, 86.0),
    ("Adjustable Kettlebell 20kg", "Sports", "Fitness", 45.0, 129.0),
    ("Polarized Cycling Sunglasses", "Sports", "Cycling", 22.0, 74.0),
    ("Ultralight 2-Person Tent", "Sports", "Camping", 96.0, 269.0),
    ("GPS Bike Computer", "Sports", "Cycling", 78.0, 199.0),
    ("Compression Recovery Boots", "Sports", "Recovery", 140.0, 349.0),
    ("Waterproof Dry Backpack 30L", "Sports", "Outdoors", 29.0, 89.0),
    ("Resistance Band Pro Kit", "Sports", "Fitness", 12.0, 39.0),
    ("Merino Hiking Socks 3-Pack", "Sports", "Outdoors", 11.0, 36.0),
    ("Foam Massage Roller", "Sports", "Recovery", 10.0, 34.0),
]

SEGMENTS = ["Consumer", "SMB", "Enterprise"]
SEGMENT_WEIGHTS = [0.62, 0.25, 0.13]
CHANNELS = ["Organic", "Paid Search", "Referral", "Email"]
CHANNEL_WEIGHTS = [0.38, 0.30, 0.17, 0.15]
STATUSES = ["completed", "cancelled", "returned", "pending"]
STATUS_WEIGHTS = [0.76, 0.08, 0.10, 0.06]
REFUND_REASONS = ["Damaged", "Wrong Item", "Changed Mind", "Late Delivery"]


def _insert_rows(
    conn: duckdb.DuckDBPyConnection,
    table: str,
    columns: list[str],
    rows: list[tuple],
) -> None:
    """Bulk insert rows using a temporary DataFrame registration for speed."""
    df = pd.DataFrame(rows, columns=columns)
    view_name = f"_tmp_{table}"
    conn.register(view_name, df)
    cols_sql = ", ".join(columns)
    conn.execute(f"INSERT INTO {table} ({cols_sql}) SELECT {cols_sql} FROM {view_name}")
    conn.unregister(view_name)


def seed_database(db_path: Path | str | None = None, seed: int = SEED) -> dict[str, int]:
    """Create and populate the e-commerce DuckDB database with deterministic data."""
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()

    rng = random.Random(seed)
    conn = duckdb.connect(str(target))

    try:
        conn.execute(
            """
            CREATE TABLE regions (
                region_id INTEGER PRIMARY KEY,
                region_name VARCHAR NOT NULL,
                country VARCHAR NOT NULL,
                currency VARCHAR NOT NULL
            );

            CREATE TABLE customers (
                customer_id INTEGER PRIMARY KEY,
                region_id INTEGER NOT NULL REFERENCES regions(region_id),
                segment VARCHAR NOT NULL,
                acquisition_channel VARCHAR NOT NULL,
                created_at DATE NOT NULL
            );

            CREATE TABLE products (
                product_id INTEGER PRIMARY KEY,
                product_name VARCHAR NOT NULL,
                category VARCHAR NOT NULL,
                sub_category VARCHAR NOT NULL,
                unit_cost DOUBLE NOT NULL,
                list_price DOUBLE NOT NULL
            );

            CREATE TABLE orders (
                order_id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
                order_date DATE NOT NULL,
                status VARCHAR NOT NULL,
                shipping_cost DOUBLE NOT NULL,
                discount_amount DOUBLE NOT NULL,
                order_total DOUBLE NOT NULL
            );

            CREATE TABLE order_items (
                order_item_id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL REFERENCES orders(order_id),
                product_id INTEGER NOT NULL REFERENCES products(product_id),
                quantity INTEGER NOT NULL,
                unit_price DOUBLE NOT NULL,
                line_total DOUBLE NOT NULL
            );

            CREATE TABLE refunds (
                refund_id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL REFERENCES orders(order_id),
                refund_date DATE NOT NULL,
                refund_reason VARCHAR NOT NULL,
                refund_amount DOUBLE NOT NULL
            );
            """
        )

        # 1. Regions
        _insert_rows(conn, "regions", ["region_id", "region_name", "country", "currency"], REGIONS_DATA)

        # 2. Products
        products_rows = [
            (idx + 1, name, cat, sub, cost, price)
            for idx, (name, cat, sub, cost, price) in enumerate(PRODUCTS_CATALOG)
        ]
        _insert_rows(
            conn,
            "products",
            ["product_id", "product_name", "category", "sub_category", "unit_cost", "list_price"],
            products_rows,
        )

        # 3. Customers (500 customers created between 2023-01-01 and 2025-09-30)
        cust_start = dt.date(2023, 1, 1)
        cust_span = (dt.date(2025, 9, 30) - cust_start).days
        customers_rows = []
        region_weights = [0.36, 0.28, 0.18, 0.10, 0.08]
        region_ids = [r[0] for r in REGIONS_DATA]
        for cid in range(1, 501):
            region_id = rng.choices(region_ids, weights=region_weights, k=1)[0]
            segment = rng.choices(SEGMENTS, weights=SEGMENT_WEIGHTS, k=1)[0]
            channel = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]
            created_at = cust_start + dt.timedelta(days=rng.randint(0, cust_span))
            customers_rows.append((cid, region_id, segment, channel, created_at))

        _insert_rows(
            conn,
            "customers",
            ["customer_id", "region_id", "segment", "acquisition_channel", "created_at"],
            customers_rows,
        )

        # 4. Orders + Order Items (3,000 orders across 2024-01-01 .. 2025-12-31)
        order_start = dt.date(2024, 1, 1)
        order_end = dt.date(2025, 12, 31)
        order_span = (order_end - order_start).days

        customer_created_map = {row[0]: row[4] for row in customers_rows}
        product_price_map = {row[0]: row[5] for row in products_rows}
        product_ids = list(product_price_map.keys())

        orders_rows = []
        order_items_rows = []
        refunds_rows = []

        order_item_id = 1
        refund_id = 1

        for oid in range(1, 3001):
            cid = rng.randint(1, 500)
            min_date = max(order_start, customer_created_map[cid])
            if min_date > order_end:
                min_date = order_start
            days_avail = (order_end - min_date).days
            order_date = min_date + dt.timedelta(days=rng.randint(0, max(0, days_avail)))
            status = rng.choices(STATUSES, weights=STATUS_WEIGHTS, k=1)[0]

            num_items = rng.choices([1, 2, 3, 4], weights=[0.28, 0.36, 0.24, 0.12], k=1)[0]
            chosen_products = rng.sample(product_ids, k=num_items)

            order_subtotal = 0.0
            for pid in chosen_products:
                qty = rng.choices([1, 2, 3, 4], weights=[0.58, 0.25, 0.11, 0.06], k=1)[0]
                base_price = product_price_map[pid]
                # Slight price variation (+/- 5%) to simulate catalog price updates over time
                unit_price = round(base_price * rng.uniform(0.95, 1.05), 2)
                line_total = round(qty * unit_price, 2)
                order_subtotal = round(order_subtotal + line_total, 2)
                order_items_rows.append((order_item_id, oid, pid, qty, unit_price, line_total))
                order_item_id += 1

            # Discount applied at order level (creates gross vs net revenue distinction)
            has_discount = rng.random() < 0.42
            discount_rate = rng.uniform(0.05, 0.22) if has_discount else 0.0
            discount_amount = round(order_subtotal * discount_rate, 2)
            shipping_cost = 0.0 if order_subtotal >= 150.0 else round(rng.choice([5.99, 9.99, 14.99, 19.99]), 2)
            order_total = order_subtotal

            orders_rows.append((oid, cid, order_date, status, shipping_cost, discount_amount, order_total))

            # Refunds: all 'returned' orders + ~6% of 'completed' orders get 1-2 refunds (one-to-many trap)
            if status == "returned" or (status == "completed" and rng.random() < 0.06):
                num_refunds = 2 if (status == "returned" and rng.random() < 0.28) else 1
                remaining_cap = max(1.0, round(order_total - discount_amount, 2))
                for r_idx in range(num_refunds):
                    refund_delay = rng.randint(2, 28)
                    refund_date = min(dt.date(2026, 1, 20), order_date + dt.timedelta(days=refund_delay))
                    reason = rng.choice(REFUND_REASONS)
                    if num_refunds == 1:
                        amount = round(remaining_cap * rng.uniform(0.5, 1.0), 2)
                    else:
                        part = 0.45 if r_idx == 0 else 0.35
                        amount = round(remaining_cap * part, 2)
                    refunds_rows.append((refund_id, oid, refund_date, reason, amount))
                    refund_id += 1

        _insert_rows(
            conn,
            "orders",
            ["order_id", "customer_id", "order_date", "status", "shipping_cost", "discount_amount", "order_total"],
            orders_rows,
        )
        _insert_rows(
            conn,
            "order_items",
            ["order_item_id", "order_id", "product_id", "quantity", "unit_price", "line_total"],
            order_items_rows,
        )
        _insert_rows(
            conn,
            "refunds",
            ["refund_id", "order_id", "refund_date", "refund_reason", "refund_amount"],
            refunds_rows,
        )

        counts = {
            "regions": len(REGIONS_DATA),
            "products": len(products_rows),
            "customers": len(customers_rows),
            "orders": len(orders_rows),
            "order_items": len(order_items_rows),
            "refunds": len(refunds_rows),
        }
        return counts
    finally:
        conn.close()


if __name__ == "__main__":
    summary = seed_database()
    print(f"Seeded DuckDB at {DEFAULT_DB_PATH}: {summary}")
