# Docker and Compose

## The image

- **Name the full version and add its digest** for an image that goes to production: `image:1.2.3@sha256:...`. A tag can
  be moved to another image, a digest cannot. Take the digest of the index, which covers all platforms. Both stop
  security updates, so name what renews them, such as Dependabot or Renovate, or say that the user has to.
- An `ARG` before `FROM` is not visible inside a stage. Repeat it there, without a value.
- **A stage that the target does not need is skipped.** A stage `test` in the middle proves nothing until the pipeline
  builds it with `--target test`.
- `COPY` creates files as root, also after `USER`. Use `--chown` only for what the process has to write. Code it cannot
  change is safer.
- `USER` gets a number, such as `10001`, when the image runs in Kubernetes: with `runAsNonRoot` a name is refused there.
- Setting `ENTRYPOINT` drops the `CMD` of the base image. Set both.
- In a `RUN` with a pipe only the last command counts. Put `set -o pipefail &&` in front. The `sh` of Alpine and Debian
  13 knows it. In Debian 12 run that line with `["/bin/bash", "-c", "..."]`.
- A file deleted in a later `RUN` still is in the image. Create and delete it in the same one, or in another stage.

## Secrets while building

`ARG`, `ENV` and a copied file stay in the image or its history, also when a later line removes them. Mount the secret
for the one command that needs it, and let the build fail when it is missing, because without `required` it goes on:

```dockerfile
# syntax=docker/dockerfile:1
FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json .npmrc ./
RUN --mount=type=secret,id=npm_token,env=NPM_TOKEN,required=true \
    --mount=type=cache,target=/root/.npm \
    npm ci --omit=dev
```

Build it with `--secret id=npm_token,env=NPM_TOKEN`. npm reads the variable only through `.npmrc`, which holds its name
and not the value: `//registry.npmjs.org/:_authToken=${NPM_TOKEN}`.

- An attestation with `mode=max` publishes the values of build arguments, and `docker/build-push-action` adds one by
  itself for a public repository.
- `.dockerignore` names `.git`, `.env*`, keys and local dependencies. Without it `COPY . .` takes them along. A file
  `api.Dockerfile.dockerignore` next to `api.Dockerfile` replaces the common one, it does not extend it.

## Caches

- Copy the manifest and the lock file, install, and copy the code after that. Put what changes with every build, such as
  the commit in an `ARG`, below the expensive steps.
- **A cache mount is not part of the image, and the cache of a CI does not carry it over.** On a fresh runner it is
  empty. There the layers count, with `--cache-from` and `--cache-to`. `mode=max` also keeps the layers of the other
  stages.
- For a user other than root give the cache mount `uid` and `gid`, because it belongs to root. For a tool that cannot
  share its directory, such as apt, add `sharing=locked`.

## Several platforms

Without emulation a build is much faster: the compiler runs on the platform of the builder and produces code for the
target. `TARGETOS` and `TARGETARCH` have to be declared inside the stage:

```dockerfile
# syntax=docker/dockerfile:1
FROM --platform=$BUILDPLATFORM golang:1.25-alpine AS build
ARG TARGETOS TARGETARCH
WORKDIR /src
COPY . .
RUN CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -o /out/app .

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/app /app
USER 65532
ENTRYPOINT ["/app"]
```

## The running container

- **The process has to get the signal.** Write `ENTRYPOINT` and `CMD` as a list. A start script ends with `exec "$@"`.
- Process 1 ignores `SIGTERM` unless it handles it, and is killed when the time to stop is over. `init: true` or
  `--init` helps a program that has no handler or leaves dead children behind. It does not finish open requests: that is
  the job of the program.
- **A health check only marks the container.** Docker itself does not restart an unhealthy one. It uses a tool that
  exists in the image, and a distroless image has neither a shell nor `curl`.
- `start_interval` (Engine 25) finds a started service quickly without checking often later.
- The default log driver never rotates and fills the disk. Set `max-size` and `max-file`, or the driver `local`.
- Mounting `/var/run/docker.sock` gives the container root on the host.

## Compose

- **`depends_on` as a list waits for the start, not for readiness.** Use `condition: service_healthy`, and
  `service_completed_successfully` for a job such as a migration. The program still has to reconnect by itself, because
  nobody waits after a later restart.
- **While the scripts of `/docker-entrypoint-initdb.d` run, PostgreSQL already answers on its socket.** `pg_isready`
  without a host then says ready too early. Ask over TCP, as below.
- These scripts and `POSTGRES_*` work only with an empty data directory. A change of them does nothing to an existing
  volume, and neither does a new major version upgrade the data: it does not start.
- From PostgreSQL 18 the volume belongs at `/var/lib/postgresql`, not at `.../data`.
- **A published port is open to the network, past the rules of ufw.** Bind it to `127.0.0.1`, or publish none: services
  of one project reach each other by name without it.
- `compose.override.yaml` is read by itself, but not with `-f`. Lists such as `ports` are added up when files are
  merged. `!override` replaces one, `!reset []` empties it.
- `.env` fills in `${...}` in the file and does not reach the container. `environment` wins over `env_file`. An unset
  variable becomes an empty text with only a warning, so write `${DB_PASSWORD:?missing}`. A literal `$` is `$$`.
- `deploy.resources.limits` works with `docker compose up`, without a swarm.
- For a secret from a file `uid`, `gid` and `mode` do nothing. The file has to be readable for the user in the
  container.
- What only some need, such as an admin tool, gets a profile. Without `--profile` it does not start.
- **A setup for development stays small**: no limits, log settings or restart policies that nobody asked for. After a
  restart of Docker a policy also starts everything at once, because `depends_on` counts only for commands of Compose.
  The port on the host can be changed with a variable, `${WEB_PORT:-8080}`.
- Services with the same image all name the same `build` and `image`, or Compose first tries to pull it.

```yaml
services:
  app:
    build: .
    init: true
    ports: ["127.0.0.1:${WEB_PORT:-8080}:8080"]
    environment:
      DB_PASSWORD_FILE: /run/secrets/db_password
    secrets: [db_password]
    depends_on:
      db:
        condition: service_healthy
  db:
    image: postgres:18.1-alpine
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password
    secrets: [db_password]
    volumes: ["db:/var/lib/postgresql"]
    healthcheck:
      test: ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]
      interval: 10s
      start_period: 60s
      start_interval: 1s
secrets:
  db_password:
    file: ./secrets/db_password.txt
volumes:
  db:
```

`DB_PASSWORD_FILE` works only when the program reads it. The official database images do.

## Check

`docker build --check .` finds common mistakes without building, `hadolint` finds more. Then build it, run it as its
user, and stop it: `docker stop` that takes until the time limit shows a lost signal. `docker compose config -q` checks
the file. **Without `-q` it prints every secret from the environment.** Never run `down -v` or `prune` to get a clean
state: both delete data that may not be yours.
