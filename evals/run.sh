#!/usr/bin/env bash
# Runs the evals: all of them, or with more options, such as --case submit-asks-first. It costs money, see CONTRIBUTING.md.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# The git of the Command Line Tools does not work in the sandbox of a run, and one in the home directory cannot be read.
# Claude finds these by itself.
if [ "$(uname)" = Darwin ] && [ ! -x /opt/homebrew/bin/git ] && [ ! -x /usr/local/bin/git ]; then
  echo "The evals need another git than the one of the Command Line Tools: brew install git" >&2
  exit 1
fi

exec claude plugin eval . --scaffold --ablation none --allow-tools Bash Write Edit --no-publish --max-cost-usd 5 "$@"
