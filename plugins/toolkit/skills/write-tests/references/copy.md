# Breaking code in a copy

The purpose is to see a test fail, without a trace in the project.

## Make the copy

- Keep the copy and every helper script in one temporary directory. Remove it at the end, or name its path in the summary
  if you may not remove it.
- **Leave `.git` out.** In a git worktree it is a file that points to the original, so `git add` or `git stash` in the
  copy changes the original.
- Copy uncommitted and ignored files too: the tests may need generated code or local settings.
- Copy links as links: `cp -R`, not `cp -RL`. Links inside the project, such as npm workspaces, then lead into the copy.
- Take the smallest part that runs on its own. If a package uses its neighbours, copy the repository from its root.
- **Give the copy its own database and services.** Its settings still name the original ones, and a `DELETE` without its
  condition empties the user's database. If you cannot separate them, do not break code that writes or deletes.
- Use short commands with the paths written out: a long one with shell functions and variables is often refused.

## Break and restore

1. Run the new tests in the copy before you break anything. The result has to be the same as in the project.
2. Keep a clean version of each file you will break, and put it back from there after every break.
3. Break one thing at a time and run only the tests that should notice. If they fail to compile or start, that is not a
   caught fault: choose another break.
4. If the code has a bug that a test shows, correct it in the copy first. Your new tests have to pass then; other
   failures may stay as they were. Break that version, or a red test hides the result.

If the project has a mutation testing tool, run it on the files you tested instead. Use the copy when it edits files in
place.

## When a break has no effect

Print the path of the file the test loads. The usual reasons that it is not yours:

| Project | Reason | What to do |
| --- | --- | --- |
| PHP | `vendor` is a link: Composer finds the project from the real place of `vendor`, so it loads the original classes | copy `vendor` |
| Python | a copied virtual environment and an editable install keep absolute paths to the original | run `python -m <runner>` with `PYTHONPATH` set to the source directory of the copy |
| Python | a quick edit that keeps the file size can run the old bytecode | set `PYTHONDONTWRITEBYTECODE=1` and copy without `__pycache__` |
| JavaScript | a workspace package is loaded from its built `dist` | build that package again |
| Java | Maven takes a neighbouring module from the local repository | `mvn -pl <module> -am test -Dtest=<Test> -Dsurefire.failIfNoSpecifiedTests=false`. Without the last option the build stops in the neighbouring module, which has no such test |
| any | containers mount the original directory | run without them, or mount the copy |

Go needs no copy for code that writes to no database or service: `go test -count=1 -overlay=/tmp/overlay.json ./...` replaces files for one run. The JSON is
`{"Replace": {"/abs/original.go": "/abs/broken.go"}}`. Use absolute paths, because one that does not match is ignored
without a message. Files read while the test runs, settings included, and programs it starts are still the original
ones.
