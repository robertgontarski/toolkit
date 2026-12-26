#!/usr/bin/env bash
# A small command line program without an export, on a feature branch.
set -euo pipefail
[ -z "$(ls -A)" ] || { echo "Run this in an empty directory, it creates a repository." >&2; exit 1; }

git init -q -b main
git config user.name "Eval"
git config user.email "eval@example.com"
mkdir -p shop tests

cat > README.md <<'EOF'
# shop

Orders in SQLite. `python3 -m shop list` prints them. Tests: `python3 -m unittest discover -s tests`.
EOF

touch shop/__init__.py
cat > shop/store.py <<'EOF'
import sqlite3


def connect(path="shop.db"):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, customer TEXT, total_cents INTEGER)")
    return db


def all_orders(db):
    return db.execute("SELECT id, customer, total_cents FROM orders ORDER BY id").fetchall()
EOF

cat > shop/__main__.py <<'EOF'
import sys

from shop import store


def main(arguments):
    if arguments != ["list"]:
        print("usage: python3 -m shop list", file=sys.stderr)
        return 2
    for order_id, customer, total in store.all_orders(store.connect()):
        print(order_id, customer, total)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
EOF

cat > tests/test_store.py <<'EOF'
import unittest

from shop import store


class StoreTest(unittest.TestCase):
    def test_orders_are_sorted_by_id(self):
        db = store.connect(":memory:")
        db.executemany("INSERT INTO orders VALUES (?, ?, ?)", [(2, "Bob", 500), (1, "Ann", 900)])
        self.assertEqual(store.all_orders(db), [(1, "Ann", 900), (2, "Bob", 500)])


if __name__ == "__main__":
    unittest.main()
EOF

git add -A
git commit -q -m "feat: list orders"
git switch -q -c feat/export
