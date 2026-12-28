# Terraform and OpenTofu

Look first which of the two the project runs, `terraform` or `tofu`, and in which version. What is said here holds for
both, unless one is named. OpenTofu has some features from another version, which then stands next to it.

## Versions

- **The lock file holds only providers.** For a module from a registry write the exact version, for one from git
  `?ref=<commit>`: otherwise the next `init` on a fresh machine takes the newest that fits.
- `~> 1.2` allows every 1.x from 1.2, `~> 1.2.0` only 1.2.x. Set `required_version` too.
- Commit `.terraform.lock.hcl`. When people and the pipeline have other systems, or a mirror is in use, add their
  checksums with `providers lock -platform=linux_amd64 -platform=darwin_arm64`. The pipeline runs `init
  -lockfile=readonly`.

## State

- **Everything in the state is plain text, `sensitive = true` included.** It only hides the value in the output. A saved
  plan holds the same secrets, so an artifact of a pipeline with a plan is one too: short life, few readers.
- To keep a secret out, pass it as an `ephemeral` variable (1.10) into a write-only argument (1.11), if the provider has
  one. OpenTofu has both from 1.11. Otherwise let the platform create the password itself. OpenTofu can encrypt state
  and plan.
- The state is remote, locked and versioned. The S3 backend does **not** lock by itself: `use_lockfile = true` (1.10).
  The table in DynamoDB is deprecated. During the change both may be set.
- Credentials for the backend come from the environment. With `-backend-config` they end up in `.terraform` and in every
  plan.
- **Production has a state of its own**, with its own credentials. A workspace shares the backend and its rights, so it
  does not separate environments. Small states also limit what one mistake reaches.

## Changing without destroying

**A new name is a new resource**: the old one is destroyed. That includes moving it into a module and changing `count`
to `for_each`. Say it in the code, so that the plan shows it and everybody gets it:

```hcl
moved {
  from = terraform_data.queue[0]
  to   = terraform_data.queue["orders"]
}

removed {
  from = terraform_data.legacy

  lifecycle {
    destroy = false
  }
}

resource "terraform_data" "queue" {
  for_each = toset(["orders", "mails"])
  input    = each.key
}
```

- `moved` needs 1.1, `import` 1.5, `removed` 1.7. They replace `state mv`, `import` and `state rm`, which change the
  shared state at once and without a review. Keep `moved` in a module that others use.
- In OpenTofu `removed` takes `lifecycle` only from 1.10. From 1.7 to 1.9 leave it out: the block then only forgets the
  resource and destroys nothing.
- **With `count` over a list, taking out the first item renames all others.** Use `for_each` with a key that never
  changes. Its keys must be known while planning and must not be sensitive.
- **`prevent_destroy` does not protect a resource whose block is deleted.** What must never go, such as a database, also
  gets the protection of the platform, such as `deletion_protection`.
- `create_before_destroy` needs a name that may exist twice, such as `name_prefix`. It also spreads to everything the
  resource depends on.
- `ignore_changes` only for what another system owns, such as the number of instances set by an autoscaler, with the
  reason as a comment. `ignore_changes = all` hides every later change.

## Reading a plan

- Look for `-/+`, `must be replaced`, `forces replacement` and `will be destroyed`, and name each to the user with what
  is lost. The count at the end is not enough: `1 to add, 1 to destroy` can be the database.
- `(known after apply)` can hide a replacement. A `depends_on` on a module makes many values unknown: refer to a value
  instead.
- **Apply exactly the plan that was read**: `plan -out=tfplan`, then `apply tfplan`, which asks nothing. A new plan in
  the second job can hold something else.
- `plan -detailed-exitcode` returns 2 for changes and 1 for an error. A script that takes every code but 0 for an error
  stops on each change.
- `-target` leaves the rest different from the code. It is for an emergency, not for the pipeline.

## Modules

- Do not configure a `provider` inside a module that is called with `count` or `for_each`: it is refused. Pass it with
  `providers`.
- A `variable` gets a type, a description, and a `validation` where a wrong value would be expensive. A `check` block
  only warns, a `precondition` stops.
- **`terraform test` creates real resources** unless the `run` block says `command = plan` or uses mocks (1.7, OpenTofu
  1.8).
- Do not wrap a single resource into a module that only passes on its arguments.

## OpenTofu

It reads the same files, but it is no longer the same tool. Encrypted state, `for_each` for a `provider` and variables
in a backend exist only there. Variables in the `source` of a module work in Terraform from 1.15. A project that uses
one of these cannot go back without work. Do not switch the tool or its version along the way: a newer one can write a
state that the older one refuses to read.

## Check

`fmt -check -recursive`, then `init -backend=false` and `validate`, which need no credentials. `init` downloads the
providers. **`validate` knows neither the account nor the state**: names that are taken, missing rights, quotas and
replacements show only in `plan`. A `plan` reads the live environment with real credentials and locks the state, so it
needs a yes. Never run `apply`, `destroy`, `import`, `taint` or `state` commands that write. Going back means applying
the old code: it restores the settings, but not the data of something that was replaced.
