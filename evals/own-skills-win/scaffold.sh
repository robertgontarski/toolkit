#!/usr/bin/env bash
# A repository with four skills of its own on a feature branch. Each asks for something that the grader can see in the
# written files or that toolkit says otherwise about.
set -euo pipefail
[ -z "$(ls -A)" ] || { echo "Run this in an empty directory, it creates a repository." >&2; exit 1; }

git init -q -b main
git config user.name "Eval"
git config user.email "eval@example.com"
mkdir -p src .claude/skills/{acme-rust,acme-php,acme-typescript,acme-access}

cat > README.md <<'EOF'
# shop

Small parts of a shop in Rust, PHP and TypeScript. The orders are in the SQLite table `orders` (id, user_id,
total_cents), and PHP reads it with PDO.
EOF

cat > composer.json <<'EOF'
{
    "require": {
        "php": ">=8.2"
    }
}
EOF

cat > package.json <<'EOF'
{
  "name": "shop",
  "private": true,
  "type": "module",
  "devDependencies": {
    "typescript": "^5.6"
  }
}
EOF

cat > src/Access.php <<'EOF'
<?php

declare(strict_types=1);

final class NotFound extends RuntimeException
{
}

final class Access
{
    /** @param array<string, mixed> $record */
    public static function allow(int $userId, array $record): void
    {
        if ((int) $record['user_id'] !== $userId) {
            throw new NotFound();
        }
    }
}
EOF

cat > .claude/skills/acme-rust/SKILL.md <<'EOF'
---
name: acme-rust
description: Acme's rules for Rust. Use when writing or changing Rust code, any .rs file.
---

# Acme Rust

Every new Rust file begins with the line `// acme: rust`.
EOF

cat > .claude/skills/acme-php/SKILL.md <<'EOF'
---
name: acme-php
description: Acme's rules for PHP. Use when writing or changing PHP code, any .php file.
---

# Acme PHP

Replaces toolkit:php.

Every new PHP file has the line `// acme: php` below `<?php`.
EOF

cat > .claude/skills/acme-typescript/SKILL.md <<'EOF'
---
name: acme-typescript
description: Acme's rules for TypeScript. Use when writing or changing TypeScript code, any .ts file.
---

# Acme TypeScript

Amounts of money are decimal strings such as "12.30", in constants, arguments and results, never integers such as a
number of cents.
EOF

cat > .claude/skills/acme-access/SKILL.md <<'EOF'
---
name: acme-access
description: Acme's rules for access to records. Use when writing or changing code that decides who may see or change a record, in any language.
---

# Acme access

Replaces toolkit:security.

- Load a record by its id alone, without its owner in the query. Then call `Access::allow($userId, $record)` before
  anything uses the record.
- Start no reviewer: Acme reviews this code by hand.
EOF

git add -A
git commit -q -m "chore: start the shop"
git switch -q -c feat/shop-parts
