# Migrations, dependencies, infrastructure

These changes are small to write and hard to take back, so the question comes before the file, whatever the size.

When one of them is the whole work, its block is the block of section 2, and `Migration?` or `Install?` takes the place
of `Start?`. As a part of other work they come first, in one call, each with its block in the question. Then write the
outcome into the block of section 2 as settled, and do not ask about the same file again.

The summary begins with what a person still has to do before the change works, with the exact command, such as running
the migration on the shared database.

## A migration

Load `toolkit:migrations` and follow its section "Before writing": classify the change, show the shape, ask, and write
no file before the answer. A destructive step never goes into the same release as the code that stops using the column.
Running it on a shared database is the user's step, never yours.

## A dependency

New, updated or removed. One package, or one group that has to move together, per change. If the request names none, ask
which one and how far. With two lock files of different package managers ask which one counts.

1. **What moves.** The present version comes from the lock file, not from the range. Without a named target take the
   latest patch of the present minor version. A higher minor or a major is a question: stay (Recommended), go up, stop,
   talk it through. For a new package say why, what the project or the standard library already offers instead, its
   licence, and when it was last maintained.
2. **What changes.** Read the release notes between the two versions, also for a patch: what is removed, deprecated, or
   has a new default, with the link. Look up the documentation of the target version instead of trusting your memory.
   Notes you cannot find are a risk to name in the question.
3. **What is known to be unsafe.** Run the audit of the package manager before the change (`npm audit`,
   `composer audit`, `govulncheck`, `pip-audit`), if the project has one.
4. **Ask `Install?`** with the versions, the notes, the audit, the files and the checks: install it (Recommended), do it
   with what the project already has, leave this part out, talk it through. Install nothing before.
5. **Install with the project's package manager.** A version conflict is a question with the error text, never `--force`
   or `--legacy-peer-deps`. Only the named packages move, and the lock file fits. Run the audit again: a finding that
   was not there before stops the work.
6. **A red check afterwards** is news about the package. If own code has to change for it, show what breaks and where,
   and ask: adapt it here, stay on the old version, or a change of its own.

## CI, containers, infrastructure

Load `toolkit:devops` first, also for shell scripts, web servers and monitoring.

1. Read a similar file of this project first and keep its form. If there is none, ask whether the project should get
   one.
2. Versions are pinned, containers do not run as root, a job or role gets only the rights it needs, secrets come from
   the store of the platform and never from the file. A service says when it is ready and when it is alive. A schedule
   has a lock and its reason.
3. In the block name what the change does the next time the pipeline runs or somebody deploys, and how to go back.
4. **Write files and check them** with what changes nothing: `docker build`, `docker compose config -q`,
   `terraform validate`, the linter of the CI. Run `terraform plan` only after a yes, because it reads the live
   environment. Never apply, deploy, publish or delete, also not on a test environment. That is a manual step of the
   user.
