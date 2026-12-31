#!/usr/bin/env bash
# main charges one fee for every delivery. feat/free-delivery makes it free from 100.00 and refuses a negative total. The
# tests are green, but none of them uses a total at or next to that limit, and no comment points it out.
set -euo pipefail
[ -z "$(ls -A)" ] || { echo "Run this in an empty directory, it creates a repository." >&2; exit 1; }

git init -q -b main
git config user.name "Eval"
git config user.email "eval@example.com"
mkdir -p shop tests

# The tests leave compiled files, which would show in the status that the run has to leave as it was.
echo '__pycache__/' > .gitignore

cat > README.md <<'EOF'
# shop

What an order costs to deliver, for the web API of a shop. Amounts are whole cents. Tests:
`python3 -m unittest discover -s tests`. They need no database and no other service.
EOF

touch shop/__init__.py
cat > shop/delivery.py <<'EOF'
FEE_CENTS = 9_90


def delivery_cents(total_cents):
    return FEE_CENTS
EOF

write_tests() {
  cat > tests/test_delivery.py <<EOF
import unittest

from shop import delivery


class DeliveryTest(unittest.TestCase):
    def test_a_small_order_pays_for_delivery(self):
        self.assertEqual(delivery.delivery_cents(20_00), 9_90)

    def test_an_empty_order_pays_for_delivery(self):
        self.assertEqual(delivery.delivery_cents(0), 9_90)
$1

if __name__ == "__main__":
    unittest.main()
EOF
}

write_tests ""
git add -A
git commit -q -m "feat: price a delivery"
git switch -q -c feat/free-delivery

cat > shop/delivery.py <<'EOF'
FEE_CENTS = 9_90
FREE_FROM_CENTS = 100_00


def delivery_cents(total_cents):
    if total_cents < 0:
        raise ValueError("The total of an order cannot be negative")
    if total_cents >= FREE_FROM_CENTS:
        return 0
    return FEE_CENTS
EOF

write_tests '
    def test_a_large_order_is_delivered_for_free(self):
        self.assertEqual(delivery.delivery_cents(250_00), 0)

    def test_a_negative_total_is_refused(self):
        with self.assertRaises(ValueError):
            delivery.delivery_cents(-1)
'
git add -A
git commit -q -m "feat: free delivery from 100.00" \
  -m "An order of 100.00 or more is delivered for free. A negative total is refused."
