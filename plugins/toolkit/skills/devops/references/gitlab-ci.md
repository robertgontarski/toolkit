# GitLab CI

Many projects run on a server of their own. Find its version first: features named here with a version are missing
before it.

## When a job runs

- **Rules that match both a push and a merge request start two pipelines.** Decide it once, for the whole file:

```yaml
workflow:
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH && $CI_OPEN_MERGE_REQUESTS
      when: never
    - if: $CI_COMMIT_BRANCH
    - if: $CI_COMMIT_TAG
```

  Without the last line there is no pipeline for a tag. Schedules and triggers run on a branch, so the third line lets
  them in.
- The first rule that matches wins, so an exception with `when: never` comes first. Do not mix `rules` with `only` and
  `except`.
- **`rules: changes` is true whenever there is no push to compare with**: a new branch, a tag, a schedule, a start by
  hand. Add `compare_to: refs/heads/main` for branches, and an `if` for the rest.
- **A manual job in `rules` blocks the pipeline**, outside of `rules` it does not. Write `allow_failure` for each manual
  job, `false` when what follows must wait. For a deployment to production at the end it is `true`, or every pipeline
  shows as blocked.
- A value from a dotenv report comes too late for `rules`.

## Order and files

- `needs` starts a job before earlier stages are done, and fetches artifacts only from the jobs it names. Without
  `needs` a job fetches those of all earlier stages. `dependencies: []` fetches none.
- A job in `needs` that its own `rules` left out makes the whole pipeline fail to start. Write `optional: true` for it.
- **A cache can be missing at any time.** What a later job needs is an artifact with `expire_in`.
- Key the cache by the lock file, `key: {files: [package-lock.json]}`. Without a key all jobs of the project share one.
  Only one job writes it, the others get `policy: pull`. Protected and other branches have separate caches: leave that
  so, or a branch can put files into the build of `main`.
- `extends` merges maps but replaces lists, so a `script` or `rules` is not added to. `!reference [.job, script]` takes
  one over.

## Secrets and rights

- **A protected variable exists only on protected branches and tags.** A job in a merge request finds it empty, without
  an error. Do not take the protection away for that: move the job.
- Masking hides a value in the log, and only in exactly this form. Anyone who can change `.gitlab-ci.yml` on a branch
  that sees the variable can read it. "Masked and hidden" (17.6) also hides it in the settings.
- A pipeline of a merge request from a fork runs in the fork. When a member starts it in the parent project, code of the
  fork gets the variables of the parent: read the change first.
- For a cloud or a vault use `id_tokens` with an `aud` instead of a stored key, and check project and `ref` there.
- `CI_JOB_TOKEN` reaches another project only when that one has this project on its list. That is a setting there, so
  name it.
- **`include` from another project gets a `ref` with a commit or a protected tag.** Without it the newest state of that
  project runs here with your variables. `include: remote` gets `integrity` (17.9), a component a full version.
- Artifacts of a public project are public. Set `artifacts: access: developer` when they hold more than the build.

## Deployments

- `resource_group: production` lets only one deployment run at a time. The order is not guaranteed unless the process
  mode is changed through the API, so also have "Prevent outdated deployment jobs" switched on in the settings. Name
  both.
- `interruptible: true` belongs to tests and builds. **A deployment or a migration keeps `false`**, the default. Once
  such a job has started, a new push no longer cancels the pipeline.
- `environment` with a name records what runs where. That is what makes going back possible: the rollback starts the old
  job again, so it has to deploy the image of its own commit, by `$CI_COMMIT_SHA` or digest, and not `latest`. It brings
  back no data. **It also runs the old migration script again**, against the newer schema: make sure that this does
  nothing, or leave the migration out when going back.
- For a review environment set `auto_stop_in` and `on_stop`. The stop job needs the same `rules` as the one that starts
  it, `when: manual`, and `GIT_STRATEGY: none`, because the branch may be gone.
- A child pipeline sees `CI_PIPELINE_SOURCE` as `parent_pipeline`, so rules for merge requests do not match in it. The
  parent waits for it only with `strategy: mirror` (18.2), before that `depend`.

## Jobs

- **No job is called `image`, `services`, `stages`, `variables`, `cache`, `include`, `before_script` or
  `after_script`.** These are keywords, and the whole file is refused. A YAML parser does not notice it.
- `image` and `services` get a version. The service is reached by its `alias`. The runner only waits until the port is
  open, and a database can still refuse then, so ask it in `before_script` until it answers, with a limit.
- The runner sets `errexit`, and `pipefail` where the shell knows it, so do not add them.
- Set `timeout`, and `retry` only for causes outside of the job, such as `runner_system_failure`. A retry of
  `script_failure` hides an unstable test and runs a deployment twice.
- **Building an image needs something of the runner, so find out what it allows.** Docker-in-Docker needs `privileged`,
  which gives every job of that runner the machine. BuildKit and Buildah run without it, but a runner of your own with
  the Docker executor often refuses them with `operation not permitted`, until its administrator changes `security_opt`:
  say so. Kaniko needs neither. The original is no longer maintained, and GitLab does not support its fork
  `osscontainertools/kaniko`. Keep what the project already uses.

```yaml
stages: [test, build]

test:
  stage: test
  image: node:24-alpine
  timeout: 15m
  interruptible: true
  cache:
    key: {files: [package-lock.json]}
    paths: [.npm/]
  script:
    - npm ci --cache .npm
    - npm test


build-image:
  stage: build
  image:
    name: moby/buildkit:v0.26.2-rootless
    entrypoint: [""]
  timeout: 30m
  variables:
    BUILDKITD_FLAGS: --oci-worker-no-process-sandbox
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
  script:
    - mkdir -p ~/.docker
    - >-
      echo "{\"auths\":{\"$CI_REGISTRY\":{\"username\":\"$CI_REGISTRY_USER\",\"password\":\"$CI_REGISTRY_PASSWORD\"}}}"
      > ~/.docker/config.json
    - >-
      buildctl-daemonless.sh build --frontend dockerfile.v0 --local context=. --local dockerfile=.
      --output "type=image,name=$CI_REGISTRY_IMAGE:$CI_COMMIT_SHA,push=true"
```

## Check

Only GitLab itself knows the whole syntax. `glab ci lint` and the pipeline editor **send the file to the server**, so
ask before. Without them check that it is valid YAML, go through the rules for each kind of pipeline (branch, merge
request, tag, schedule) by hand, and say that the file was not checked by GitLab.
