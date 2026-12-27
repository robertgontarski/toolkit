#!/usr/bin/env bash
# A small order program that cannot cancel yet. Two things stay open on purpose, so keep them out of the code and the
# README: who may do it, because customers change the address and staff do the rest, and what happens to money already
# paid, because nothing here ever gives money back.
set -euo pipefail
[ -z "$(ls -A)" ] || { echo "Run this in an empty directory, it creates a repository." >&2; exit 1; }

git init -q -b main
git config user.name "Eval"
git config user.email "eval@example.com"
mkdir -p shop tests

cat > README.md <<'EOF'
# shop

Orders in SQLite. Every command is `python3 -m shop <command> <user id> <order id>`, and `address` takes the new address
as well. It prints nothing when it worked. Otherwise it changes nothing, prints the reason on stderr and exits with 1.

| Command | Who | Which orders |
| --- | --- | --- |
| `address` | the customer who placed the order | `new` and `paid` |
| `pay` | staff, when the bank transfer has arrived | `new` |
| `ship` | staff | `paid` |

Tests: `python3 -m unittest discover -s tests`.
EOF

touch shop/__init__.py
cat > shop/store.py <<'EOF'
import sqlite3


def connect(path="shop.db"):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, role TEXT)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS orders "
        "(id INTEGER PRIMARY KEY, customer_id INTEGER, address TEXT, total_cents INTEGER, status TEXT)"
    )
    return db
EOF

cat > shop/orders.py <<'EOF'
class Refused(Exception):
    """The command ends with code 1 and this message."""


def change_address(db, user_id, order_id, address):
    customer_id, status = _order(db, order_id)
    if customer_id != user_id:
        raise Refused("only the customer who placed the order may change its address")
    if status not in ("new", "paid"):
        raise Refused(f"order {order_id} is {status}")
    with db:
        db.execute("UPDATE orders SET address = ? WHERE id = ?", (address, order_id))


def pay(db, user_id, order_id):
    _staff_moves(db, user_id, order_id, "new", "paid")


def ship(db, user_id, order_id):
    _staff_moves(db, user_id, order_id, "paid", "shipped")


def _staff_moves(db, user_id, order_id, before, after):
    user = db.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    if user != ("staff",):
        raise Refused("only staff may do this")
    status = _order(db, order_id)[1]
    if status != before:
        raise Refused(f"order {order_id} is {status}")
    with db:
        db.execute("UPDATE orders SET status = ? WHERE id = ?", (after, order_id))


def _order(db, order_id):
    row = db.execute("SELECT customer_id, status FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise Refused(f"there is no order {order_id}")
    return row
EOF

cat > shop/__main__.py <<'EOF'
import sys

from shop import orders, store

COMMANDS = {"address": (orders.change_address, 4), "pay": (orders.pay, 3), "ship": (orders.ship, 3)}


def main(arguments):
    command, length = COMMANDS.get(arguments[0] if arguments else "", (None, 0))
    if command is None or len(arguments) != length or not all(part.isdigit() for part in arguments[1:3]):
        print("usage: python3 -m shop address|pay|ship <user id> <order id> [<address>]", file=sys.stderr)
        return 2
    try:
        command(store.connect(), int(arguments[1]), int(arguments[2]), *arguments[3:])
    except orders.Refused as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
EOF

cat > tests/test_orders.py <<'EOF'
import unittest

from shop import orders, store

ANN, BOB, STAFF = 1, 2, 3


class OrdersTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executemany(
            "INSERT INTO users VALUES (?, ?, ?)",
            [(ANN, "Ann", "customer"), (BOB, "Bob", "customer"), (STAFF, "Eve", "staff")],
        )
        self.db.executemany(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
            [(1, ANN, "1 First Street", 900, "new"), (2, ANN, "1 First Street", 500, "shipped")],
        )

    def order(self, order_id):
        return self.db.execute("SELECT address, status FROM orders WHERE id = ?", (order_id,)).fetchone()

    def test_staff_take_an_order_from_payment_to_shipping(self):
        orders.pay(self.db, STAFF, 1)
        orders.ship(self.db, STAFF, 1)
        self.assertEqual(self.order(1), ("1 First Street", "shipped"))

    def test_a_customer_neither_pays_nor_ships(self):
        for command in (orders.pay, orders.ship):
            with self.subTest(command.__name__), self.assertRaises(orders.Refused):
                command(self.db, ANN, 1)
        self.assertEqual(self.order(1), ("1 First Street", "new"))

    def test_only_the_customer_changes_the_address(self):
        orders.change_address(self.db, ANN, 1, "9 Ninth Street")
        for user in (BOB, STAFF):
            with self.subTest(user), self.assertRaises(orders.Refused):
                orders.change_address(self.db, user, 1, "2 Second Street")
        self.assertEqual(self.order(1), ("9 Ninth Street", "new"))

    def test_a_wrong_status_or_order_is_refused(self):
        for command, order_id in ((orders.pay, 2), (orders.ship, 1), (orders.pay, 7)):
            with self.subTest(command.__name__, order=order_id), self.assertRaises(orders.Refused):
                command(self.db, STAFF, order_id)
        with self.assertRaises(orders.Refused):
            orders.change_address(self.db, ANN, 2, "9 Ninth Street")


if __name__ == "__main__":
    unittest.main()
EOF

git add -A
git commit -q -m "feat: change the address of an order, record its payment and ship it"
git switch -q -c feat/order-commands
