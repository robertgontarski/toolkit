# Sentry

This is about the SDK in the project, its build and its settings, not about running the server. **Names and defaults
differ between SDKs and change with major versions.** Read the version in the lock file and its documentation first.

## Start

- `init` comes before everything it is to watch. In Node a file of its own, loaded with `node --import
  ./instrument.mjs`.
- **Set `environment` and `release` from the deployment.** Without `environment` everything counts as `production`, also
  a laptop. Without a DSN the SDK sends nothing: that is how it is switched off for tests.
- The release is the same text in the SDK, the build and the deployment, such as the commit. Its name is shared by the
  whole organisation, so put the name of the project in front, `shop-api@1.4.2`. No slash and no space.
- **The DSN may be public, the auth token may not.** The token belongs only into the build, from the store of the
  pipeline, as a token of the organisation for CI. It never has a prefix such as `NEXT_PUBLIC_` or `VITE_`.

## Source maps

- **Upload them in the build, before the release goes live.** Errors that came before stay unreadable.
- The plugin of the bundler writes an id into the file and its map, and Sentry matches by that. So deploy exactly the
  files that were uploaded, and do not build a second time.
- **Do not publish the maps**: they contain the source. Let the plugin remove them, `sourcemaps.delete` in newer
  versions and `filesToDeleteAfterUpload` in older ones, and look into the finished directory for `*.map`.
- Decide whether a failed upload stops the build. Without a word it is noticed only at the next error.

## What is sent

- Newer SDKs for JavaScript (from 10.57) have `dataCollection` instead of `sendDefaultPii`. **From version 11 cookies,
  headers, bodies and the address are collected unless you switch them off**, so an update alone can begin to send
  personal data. For Python local variables are part of the stack trace by default.
- Remove what must not leave the house in the SDK, in `beforeSend`. Scrubbing on the server works only on what has
  already been sent. The hook covers errors: transactions, spans, logs and replays have their own.
- Put an id into `setUser`, no name or e-mail address, unless the project decided otherwise.
- `beforeSend` must not throw, and it returns the event. A forgotten `return` drops everything.

## Volume and noise

- Keep `sampleRate` for errors at 1.0 and reduce what comes in at the source: `ignoreErrors`, the filters of the
  project. An expected refusal, such as a wrong password, is no error at all.
- `tracesSampleRate: 1.0` is for trying out. `tracesSampler` wins over it, and takes health checks out. A service that
  is called follows the decision of the caller.
- `tracePropagationTargets` names your own services, or the tracing headers also go to others.
- **Do not log and capture the same error at every level**, or one failure is three issues.

## Grouping

- An id or a time in the message makes a new issue each time. Give a constant message and put the value into a tag or
  the context.
- `fingerprint: ["{{ default }}", kind]` splits further, a fixed one puts together. One fixed value for everything hides
  new errors in an old issue. A change works only for new events.

## Ending

**A short process ends before the event is sent.** In a script, a job or a function call `await Sentry.flush(2000)` or
`close` before the end, also on the way of an error. `process.exit()` directly after `captureException` loses it.
Frameworks and the wrappers for functions often do it already: look before you add it.

## Alerts and jobs

- Alert on a new or returned issue in `production`, and on many events or users in a time. Not on each event.
- For a scheduled job send a check-in at the start and one with `ok` or `error` at the end, and set the margin and the
  longest run. It then also reports a job that never started.
- Alert rules live in the settings and not in the code. Write down what to create, or use what the project has, such as
  Terraform.

## Check

Nothing checks this without an account. Run the build without the token to see that it still works, look for maps in the
result, and test `beforeSend` as a plain function with an event that holds a password. An event that really reaches
Sentry is the step of the user: give the command, and name the project and environment it will appear in.
