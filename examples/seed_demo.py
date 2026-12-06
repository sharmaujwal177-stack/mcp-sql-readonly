"""Create examples/demo.sqlite: a small shop database to try the server against."""
import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("demo.sqlite")
out.unlink(missing_ok=True)
rng = random.Random(42)
con = sqlite3.connect(out)
con.executescript("""
CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, city TEXT, signed_up DATE);
CREATE TABLE products  (id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT, price_inr INTEGER NOT NULL);
CREATE TABLE orders    (id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id),
                        product_id INTEGER REFERENCES products(id), qty INTEGER, ordered_on DATE);
""")
cities = ["Bengaluru", "Pune", "Delhi", "Mumbai", "Jaipur", "Kochi", "Jammu"]
products = [("Masala Chai 250g", "tea", 180), ("Filter Coffee 500g", "coffee", 420), ("Steel Tumbler", "kitchen", 350),
            ("Cast Iron Tawa", "kitchen", 1450), ("Assam Gold 100g", "tea", 520), ("Cold Brew Kit", "coffee", 899)]
con.executemany("INSERT INTO products(name, category, price_inr) VALUES (?,?,?)", products)
start = date(2026, 1, 1)
for i in range(1, 201):
    con.execute("INSERT INTO customers(name, city, signed_up) VALUES (?,?,?)",
                (f"Customer {i}", rng.choice(cities), (start + timedelta(days=rng.randrange(300))).isoformat()))
for _ in range(1500):
    con.execute("INSERT INTO orders(customer_id, product_id, qty, ordered_on) VALUES (?,?,?,?)",
                (rng.randint(1, 200), rng.randint(1, len(products)), rng.randint(1, 4),
                 (start + timedelta(days=rng.randrange(330))).isoformat()))
con.commit()
con.close()
print(f"wrote {out}")
