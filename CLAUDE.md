# toolkit

A Claude Code plugin and the marketplace that distributes it. Users receive only `plugins/toolkit/`;
everything else in the repository is for development.

- Never edit a version number or close the `## [Unreleased]` section by hand. The Release workflow does
  both through `scripts/release.py`.
- Every change under `plugins/` needs an entry under `## [Unreleased]` in `CHANGELOG.md` and, when it
  adds or renames a component, an update of the Components section in `README.md`.
- Describe only what exists. Do not list planned components as if they worked.
- `scripts/` uses only the Python standard library.
- Documentation, code and commit messages are in English. Commits follow Conventional Commits.

Checks to run before finishing a change are listed in `CONTRIBUTING.md`.
