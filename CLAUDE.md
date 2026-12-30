# toolkit

Claude Code plugins and the marketplace that distributes them. Users receive only the directory of a plugin
they install, such as `plugins/toolkit/`; everything else in the repository is for development.

- Never edit a version number, the list `plugins` in `.claude-plugin/marketplace.json` or `.github/README.md`, and
  never close the `## [Unreleased]` section by hand: the Release workflow does all of this. `.github/README.md` is the
  README of the newest release: edit `README.md`.
- Every change under `plugins/`, `site/src/`, `site/public/` or `docs/`, except `docs/plans/`, or to `README.md`,
  `assets/banner-animated.svg`, `site/astro.config.mjs`, `LICENSE` or `scripts/hook_examples.py`, needs an entry of its
  own under `## [Unreleased]` in `CHANGELOG.md`: entries that already wait do not count. A change that adds or renames a
  component also updates the Components section in `README.md`.
- Describe only what exists. Do not list planned components as if they worked.
- `scripts/` and the servers in `plugins/*/server/` use only the Python standard library. The servers must run on
  Python 3.9.
- `server/atlassian/` is the same in `plugins/jira/` and `plugins/confluence/`. Change both copies.
- Plugins are installed separately. A skill in `toolkit` may use another plugin only when it is there, and must
  say what to do without it.
- Never remove or weaken a question, a review, a decision of a hook or an entry in `tests/test_gates.py` without the
  user's explicit yes to exactly that, and give it a changelog entry of its own. Gates were once lost while skills were
  being shortened, and nobody noticed.
- `site/` is the public documentation, and no user installs it. It may use Node and npm packages. Nothing in `plugins/` or
  `scripts/` may need them.
- A change of a component also updates its page in `docs/` and `site/src/content/docs/reference/components.mdx`.
  "Describe only what exists" holds for the site and `docs/` too.
- Never rename a page of the site, those from `docs/` included, or a heading that `plugins/` or `README.md` link to.
  Installed plugins keep the old address. The one exception is a page that gets a new name together with an entry under
  `redirects` in `site/astro.config.mjs`, which leads from its old address to the new one.
- Documentation, code and commit messages are in English. Commits follow Conventional Commits.
- Every new pull request gets a label for its kind and, when users notice the change, `patch`, `minor` or `major`, as
  "Labels" in `CONTRIBUTING.md` says. Name them in the question about the pull request.
- Create an issue as "Creating an issue" in `CONTRIBUTING.md` says, with text and all settings in one question.

Checks to run before finishing a change are listed in `CONTRIBUTING.md`.
