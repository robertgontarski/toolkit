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

# A run waits only 10 minutes for a workflow and then drops its result. This is 40 minutes, as long as the longest case may
# take. It cannot stand in a case, whose `env` takes only names with EVAL_.
export CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=2400000

exec claude plugin eval . --scaffold --ablation none --allow-tools Bash Write Edit Workflow --no-publish --max-cost-usd 10 "$@"
