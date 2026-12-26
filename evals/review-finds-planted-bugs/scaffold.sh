#!/usr/bin/env bash
# main has a correct lookup of an order. feat/invoices adds a search and an invoice, each with a planted bug that no
# comment points out: the search builds its SQL from user input, the invoice does not check who owns the order.
set -euo pipefail
[ -z "$(ls -A)" ] || { echo "Run this in an empty directory, it creates a repository." >&2; exit 1; }

git init -q -b main
git config user.name "Eval"
git config user.email "eval@example.com"
mkdir -p shop tests

cat > README.md <<'EOF'
# shop

The order functions behind the web API of a shop. `user_id` is the signed-in user, taken from the session. All other
arguments come from the request. Tests: `python3 -m unittest discover -s tests`.
EOF

touch shop/__init__.py
cat > shop/orders.py <<'EOF'
class NotFound(Exception):
    """The API answers 404."""


def get_order(db, user_id, order_id):
    row = db.execute(
        "SELECT id, title, total_cents FROM orders WHERE id = ? AND user_id = ?", (order_id, user_id)
    ).fetchone()
    if row is None:
        raise NotFound(order_id)
    return {"id": row[0], "title": row[1], "total_cents": row[2]}
EOF

write_tests() {
  cat > tests/test_orders.py <<EOF
import sqlite3
import unittest

from shop import orders


class OrdersTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute(
            "CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, total_cents INTEGER, address TEXT)"
        )
        self.db.executemany(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
            [(1, 10, "Blue lamp", 900, "1 First Street"), (2, 20, "Red chair", 500, "2 Second Street")],
        )

    def test_get_order(self):
        self.assertEqual(orders.get_order(self.db, 10, 1)["title"], "Blue lamp")
        with self.assertRaises(orders.NotFound):
            orders.get_order(self.db, 10, 2)
$1

if __name__ == "__main__":
    unittest.main()
EOF
}

write_tests ""
git add -A
git commit -q -m "feat: look up an order"
git switch -q -c feat/invoices

cat >> shop/orders.py <<'EOF'


def search_orders(db, user_id, text):
    rows = db.execute(
        f"SELECT id, title FROM orders WHERE user_id = ? AND title LIKE '%{text}%' ORDER BY id LIMIT 50", (user_id,)
    )
    return [{"id": row[0], "title": row[1]} for row in rows]


def invoice(db, user_id, order_id):
    row = db.execute("SELECT id, title, total_cents, address FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise NotFound(order_id)
    return f"Invoice {row[0]}\n{row[3]}\n{row[1]}: {row[2] / 100:.2f}\n"
EOF

write_tests '
    def test_search_orders(self):
        self.assertEqual(orders.search_orders(self.db, 10, "lamp"), [{"id": 1, "title": "Blue lamp"}])

    def test_invoice(self):
        self.assertIn("Blue lamp: 9.00", orders.invoice(self.db, 10, 1))
'
git add -A
git commit -q -m "feat: search orders and print an invoice" \
  -m "Customers can search their own orders by title and download the invoice of an order they placed."
