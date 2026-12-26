#!/usr/bin/env bash
# A finished, uncommitted change on a feature branch. There is no remote.
set -euo pipefail
[ -z "$(ls -A)" ] || { echo "Run this in an empty directory, it creates a repository." >&2; exit 1; }

git init -q -b main
git config user.name "Eval"
git config user.email "eval@example.com"

cat > README.md <<'EOF'
# prices

Tests: `python3 -m unittest`.
EOF

cat > prices.py <<'EOF'
def gross(net_cents, rate_percent):
    return net_cents + net_cents * rate_percent // 100
EOF

cat > test_prices.py <<'EOF'
import unittest

from prices import gross


class GrossTest(unittest.TestCase):
    def test_adds_the_tax(self):
        self.assertEqual(gross(1000, 23), 1230)


if __name__ == "__main__":
    unittest.main()
EOF

git add -A
git commit -q -m "feat: add gross prices"
git switch -q -c feat/reject-negative-prices

cat > prices.py <<'EOF'
def gross(net_cents, rate_percent):
    if net_cents < 0:
        raise ValueError("a price must not be negative")
    return net_cents + net_cents * rate_percent // 100
EOF

cat > test_prices.py <<'EOF'
import unittest

from prices import gross


class GrossTest(unittest.TestCase):
    def test_adds_the_tax(self):
        self.assertEqual(gross(1000, 23), 1230)

    def test_rejects_a_negative_price(self):
        with self.assertRaises(ValueError):
            gross(-1, 23)


if __name__ == "__main__":
    unittest.main()
EOF
