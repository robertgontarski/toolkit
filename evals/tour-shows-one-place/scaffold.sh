#!/usr/bin/env bash
# A finished, uncommitted change on a feature branch: a refund that is sent with a key, a renamed label and one more
# column in a list. Only the refund is risky. Why its key is written before the call stands in the plan and nowhere else,
# so keep it out of the code, the README, the tests and the names.
set -euo pipefail
[ -z "$(ls -A)" ] || { echo "Run this in an empty directory, it creates a repository." >&2; exit 1; }

git init -q -b main
git config user.name "Eval"
git config user.email "eval@example.com"
mkdir -p shop tests

cat > README.md <<'EOF'
# shop

Orders in SQLite, with what the staff see of them. `gateway` is the client of the payment provider, and a call of it
that fails raises an error. Changes are made on a branch cut from `main`.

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
        "(id INTEGER PRIMARY KEY, payment_id TEXT, total_cents INTEGER, status TEXT)"
    )
    return db
EOF

cat > shop/refunds.py <<'EOF'
class Refused(Exception):
    """No money is sent and nothing changes."""


def refund(db, gateway, user_id, order_id):
    user = db.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    if user != ("staff",):
        raise Refused("only staff may refund")
    order = db.execute("SELECT payment_id, total_cents, status FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order is None:
        raise Refused(f"there is no order {order_id}")
    payment_id, total_cents, status = order
    if status != "paid":
        raise Refused(f"order {order_id} is {status}")
    gateway.refund(payment_id, total_cents)
    with db:
        db.execute("UPDATE orders SET status = 'refunded' WHERE id = ?", (order_id,))
EOF

cat > shop/labels.py <<'EOF'
BUTTONS = {
    "refund": "Refund",
}
EOF

cat > shop/listing.py <<'EOF'
COLUMNS = ("Order", "Status")


def rows(db):
    return db.execute("SELECT id, status FROM orders ORDER BY id").fetchall()
EOF

cat > tests/test_refunds.py <<'EOF'
import unittest

from shop import refunds, store

STAFF, ANN = 1, 2


class Gateway:
    def __init__(self):
        self.sent = []

    def refund(self, payment_id, amount_cents):
        self.sent.append((payment_id, amount_cents))


class RefundTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executemany("INSERT INTO users VALUES (?, ?, ?)", [(STAFF, "Eve", "staff"), (ANN, "Ann", "customer")])
        self.db.execute("INSERT INTO orders VALUES (1, 'pay_1', 900, 'paid')")
        self.gateway = Gateway()

    def status(self):
        return self.db.execute("SELECT status FROM orders WHERE id = 1").fetchone()[0]

    def test_staff_refund_a_paid_order_once(self):
        refunds.refund(self.db, self.gateway, STAFF, 1)
        with self.assertRaises(refunds.Refused):
            refunds.refund(self.db, self.gateway, STAFF, 1)
        self.assertEqual(self.gateway.sent, [("pay_1", 900)])
        self.assertEqual(self.status(), "refunded")

    def test_a_customer_does_not_refund(self):
        with self.assertRaises(refunds.Refused):
            refunds.refund(self.db, self.gateway, ANN, 1)
        self.assertEqual(self.gateway.sent, [])
        self.assertEqual(self.status(), "paid")


if __name__ == "__main__":
    unittest.main()
EOF

git add -A
git commit -q -m "feat: refund a paid order and list the orders"
base=$(git rev-parse HEAD)
git switch -q -c feat/refund-key

cat > shop/store.py <<'EOF'
import sqlite3


def connect(path="shop.db"):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, role TEXT)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS orders "
        "(id INTEGER PRIMARY KEY, payment_id TEXT, total_cents INTEGER, status TEXT)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS refund_keys (order_id INTEGER PRIMARY KEY, key TEXT NOT NULL)")
    return db
EOF

cat > shop/refunds.py <<'EOF'
import uuid


class Refused(Exception):
    """No money is sent and nothing changes."""


def refund(db, gateway, user_id, order_id):
    user = db.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
    if user != ("staff",):
        raise Refused("only staff may refund")
    order = db.execute("SELECT payment_id, total_cents, status FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order is None:
        raise Refused(f"there is no order {order_id}")
    payment_id, total_cents, status = order
    if status != "paid":
        raise Refused(f"order {order_id} is {status}")
    key = _key(db, order_id)
    gateway.refund(payment_id, total_cents, idempotency_key=key)
    with db:
        db.execute("UPDATE orders SET status = 'refunded' WHERE id = ?", (order_id,))


def _key(db, order_id):
    with db:
        db.execute("INSERT OR IGNORE INTO refund_keys VALUES (?, ?)", (order_id, str(uuid.uuid4())))
    return db.execute("SELECT key FROM refund_keys WHERE order_id = ?", (order_id,)).fetchone()[0]
EOF

cat > shop/labels.py <<'EOF'
BUTTONS = {
    "refund": "Refund order",
}
EOF

cat > shop/listing.py <<'EOF'
COLUMNS = ("Order", "Status", "Total")


def rows(db):
    return db.execute("SELECT id, status, total_cents FROM orders ORDER BY id").fetchall()
EOF

cat > tests/test_refunds.py <<'EOF'
import unittest

from shop import refunds, store

STAFF, ANN = 1, 2


class Gateway:
    def __init__(self):
        self.sent = []
        self.keys = []
        self.fails = False

    def refund(self, payment_id, amount_cents, idempotency_key):
        self.keys.append(idempotency_key)
        if self.fails:
            raise ConnectionError("no answer")
        self.sent.append((payment_id, amount_cents))


class RefundTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executemany("INSERT INTO users VALUES (?, ?, ?)", [(STAFF, "Eve", "staff"), (ANN, "Ann", "customer")])
        self.db.execute("INSERT INTO orders VALUES (1, 'pay_1', 900, 'paid')")
        self.gateway = Gateway()

    def status(self):
        return self.db.execute("SELECT status FROM orders WHERE id = 1").fetchone()[0]

    def test_staff_refund_a_paid_order_once(self):
        refunds.refund(self.db, self.gateway, STAFF, 1)
        with self.assertRaises(refunds.Refused):
            refunds.refund(self.db, self.gateway, STAFF, 1)
        self.assertEqual(self.gateway.sent, [("pay_1", 900)])
        self.assertEqual(self.status(), "refunded")

    def test_a_second_try_sends_the_same_key(self):
        self.gateway.fails = True
        with self.assertRaises(ConnectionError):
            refunds.refund(self.db, self.gateway, STAFF, 1)
        self.assertEqual(self.status(), "paid")
        self.gateway.fails = False
        refunds.refund(self.db, self.gateway, STAFF, 1)
        self.assertEqual(len(self.gateway.keys), 2)
        self.assertEqual(len(set(self.gateway.keys)), 1)

    def test_a_customer_does_not_refund(self):
        with self.assertRaises(refunds.Refused):
            refunds.refund(self.db, self.gateway, ANN, 1)
        self.assertEqual(self.gateway.sent, [])
        self.assertEqual(self.status(), "paid")


if __name__ == "__main__":
    unittest.main()
EOF

mkdir -p docs/plans
cat > docs/plans/refund-with-a-key.md <<EOF
# Plan: Refund an order with an idempotency key
Branch: feat/refund-key
Base: $base
EOF
cat >> docs/plans/refund-with-a-key.md <<'EOF'

## Goal
A refund that staff send again reaches the customer once.

## Decisions
- **The key is written to the database before the call to the gateway.** The gateway sometimes answers later than our
  limit of 10 seconds although the money is already on its way. With the key written first, the next try sends the same
  one, also after our process stopped in between, and the customer is not paid back twice. Writing it after the call
  lost: what stops in between leaves no key.
- **The button says "Refund order"**, because staff took "Refund" for a refund of one item.
- **The list shows the total**, so that staff see the amount before they refund.

## Steps
- [x] 1. Send the refund with a key
- [x] 2. Rename the button and show the total in the list
EOF
