# Shell scripts and Makefiles

Find out what runs the script: the first line, `sh script.sh`, or a pipeline. `sh` is dash in Debian and ash in Alpine,
and there arrays do not exist, and in dash neither `[[ ]]` nor `<(...)`. A script with these needs `bash` in the first
line **and** in the image.

## Where `set -euo pipefail` does not stop

- Inside a function or group called with `||`, `&&`, `!` or in an `if`: every command in it may fail, and the last one
  decides. Do not write `deploy || echo failed` when `deploy` has several steps.
- `local x=$(cmd)`, `export x=$(cmd)` and `echo "$(cmd)"` hide the failure. Declare first, assign on a line of its own.
- A loop that reads from `<(cmd)` does not notice that `cmd` failed. Write into a file first, or use a pipe with
  `pipefail`.
- `cd dir && cmd` as a line of its own goes on when `cd` fails. Write `cd dir` alone.
- It also stops where nothing is wrong: `((n++))` from 0, a `grep` without a match, and with `pipefail` `cmd | head -1`,
  when `cmd` still writes.
- With `-u` an empty array stops bash 3.2, which macOS has: write `${a[@]+"${a[@]}"}`.

## Paths and values

- **A variable in a path that is deleted is checked first**: `rm -rf -- "${APP_DIR:?}/cache"`. Empty, it would be
  `/cache`.
- Quote every variable. For options that may be missing use an array, not a text that is split.
- A pattern without a match stays as it is, so `for f in *.log` runs once with `*.log`. Begin the loop with `[ -e "$f" ]
  || continue`. File names come from `find ... -print0`, read with `read -r -d ''`, not from `ls`.
- A value from outside is never part of `eval`, `sh -c "..."` or an `ssh` command. Pass it as an argument: `sh -c 'use
  "$1"' _ "$value"`. Put `--` before file names.

## Secrets

- An argument can be read by every user in the list of processes, and stands in the log of a pipeline. Pass a secret
  through standard input or a file, such as `docker login --password-stdin` or `curl --config -`.
- **`set -x` prints them.** Leave it out of scripts with secrets, also "for debugging".
- `umask 077` before a file with a secret is written.

## Files, cleaning up, running twice

- `trap cleanup EXIT` also runs after an error, and keeps the exit code. A second `trap ... EXIT` replaces the first.
  Set it directly after the thing exists that it removes.
- Write next to the target and rename: `mktemp "$target.XXXXXX"`, then `mv`. A reader never sees half a file. `mv` from
  `/tmp` is often a copy between two disks and not atomic.
- **A script on a schedule takes a lock** and says so when it does not get it: `flock -n` on Linux. macOS has no
  `flock`, there `mkdir` is the lock. A lock on one machine does not help with several.
- Each call over the network has a limit: `curl --fail --silent --show-error --max-time 30 --retry 3`. Without `--fail`
  an error page counts as success.
- A download that is executed gets a fixed version and a checksum that stands in the script.

```bash
#!/usr/bin/env bash
set -euo pipefail

target=${1:?usage: backup.sh <file>}

exec 9>"$target.lock"
if ! flock -n 9; then
  echo "another run holds $target.lock" >&2
  exit 75
fi

part=$(mktemp "$target.XXXXXX")
trap 'rm -f -- "$part"' EXIT
pg_dump --format=custom --file="$part"
mv -- "$part" "$target"
```

## macOS and Linux

`sed -i` needs an argument on macOS (`sed -i ''`) and must not have a separate one on Linux: write into a new file, or
use `perl -pi -e`. `date -d`, `grep -P`, `stat -c`, `tac`, `shuf` and `nproc` are missing on macOS. When only the
pipeline runs the script, write for Linux and say so.

## Makefile

- **Each line of a recipe has a shell of its own**: `cd` and variables are gone on the next one. Join with `&& \`.
- Only the last command of a pipe counts, and `/bin/sh` runs it. With `SHELL := bash` and `.SHELLFLAGS := -eu -o
  pipefail -c` it stops. **`make` of macOS is 3.81: it ignores `.SHELLFLAGS` and `.ONESHELL`** without a word, so with
  it write `set -o pipefail;` into the line.
- With `.ONESHELL` only the last line of a recipe counts, unless `.SHELLFLAGS` has `-e`.
- `$` for the shell is `$$`. `$(VAR)` in a recipe is put into the script as text, like an `eval`. Export a value from
  outside and use it as `"$$VAR"`.
- A target that is not a file is `.PHONY`, or a file or directory of that name switches it off.
- `.DELETE_ON_ERROR:` removes a half written target. Without it the next run takes that for finished.
- What `make -j` may not run at the same time has a dependency. The order in the list is none.
- `VAR ?= x` takes the value from the environment. `make VAR=y` beats every assignment in the file.

```make
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DELETE_ON_ERROR:
.PHONY: test

TAG ?= dev
export TAG

test: report.txt

report.txt:
	mkdir -p logs
	printf 'tag %s\n' "$$TAG" | tee logs/test.log > $@
```

## Check

`shellcheck` finds quoting and many of the points above, and `bash -n` only the syntax. `make -n` shows the commands,
**but runs lines with `$(MAKE)` or `+` in front**, and every `$(shell ...)`. Then run the script in a temporary
directory, once so that its first command fails, and look at the exit code.
