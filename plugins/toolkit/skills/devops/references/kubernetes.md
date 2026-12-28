# Kubernetes, Helm, Kustomize

Find the version of the cluster and of Helm first, in the pipeline or the documentation. `kubectl version` asks the live
cluster of the current context, so it needs a yes.

## Probes and shutdown

- **Liveness looks only at the process itself**, never at a database or another service: a failure restarts the
  container and helps nobody. Without a way to hang that a restart cures, leave it out.
- Readiness takes one pod out of the traffic. When it checks a database that all pods share, all of them leave at once
  and users get errors from the ingress instead of the application. Check what makes this one pod unable to answer.
- A slow start gets a `startupProbe`: the other two wait until it succeeds. Do not stretch liveness for it.
- A probe with `exec` needs a program inside the image, and a distroless image has none. Let the application get a
  command for it, or copy a static one in with an init container. Do not leave a hanging worker without any check.
- The time limit of a probe is **1 second** unless set, three failures count, every 10 seconds.
- **A pod still gets requests after `SIGTERM`**, because it is taken out of the endpoints at the same time and not
  before. Let it wait a few seconds in `preStop`, then finish open requests. `preStop: {sleep: {seconds: 5}}` needs no
  shell in the image (stable in 1.34, on by default from 1.30). `terminationGracePeriodSeconds`, 30 by default, has to
  cover the wait **and** the longest request.

## Resources

- Set a request and a limit for memory. Over the limit the container is killed. A limit without a request becomes the
  request too.
- A CPU limit slows the process down, also while the node is idle, and a probe with 1 second then fails. Always set the
  CPU request. Set the limit only when the project or the cluster demands it.
- Tell the runtime about the memory, such as the heap of Java or Node: it has to stay below the limit, with room for the
  rest.

## Rollout

- By default a quarter of the pods may be missing. For a few replicas write `maxUnavailable: 0` and `maxSurge: 1`.
- **A failed rollout does not go back by itself.** It stops and reports `ProgressDeadlineExceeded` after 600 seconds.
  The pipeline has to wait with `kubectl rollout status --timeout` and fail.
- With one replica every node upgrade is an outage. A `PodDisruptionBudget` that allows no missing pod, as
  `minAvailable: 1` with one replica does, blocks the upgrade instead. `unhealthyPodEvictionPolicy: AlwaysAllow` (stable
  in 1.31) keeps broken pods from blocking it.
- **With a `HorizontalPodAutoscaler` leave `replicas` out**, or each deployment sets the number back.
- **The selector of a Deployment cannot be changed.** A new label there means deleting and creating it, with an outage.
- A changed ConfigMap or Secret restarts nothing. A mounted one is replaced after a while, one in `env` or with
  `subPath` never. Give it a name with a hash, as Kustomize does, or put the hash into an annotation of the pod, as
  below.

## Rights and isolation

- For a pod as the level `restricted` wants it: `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `capabilities:
  {drop: [ALL]}`, `seccompProfile: {type: RuntimeDefault}`. Add `readOnlyRootFilesystem: true` and an `emptyDir` for
  `/tmp` when the program allows it.
- **`runAsNonRoot` refuses an image whose `USER` is a name.** Set `runAsUser` to its number.
- An application that does not call the API gets `automountServiceAccountToken: false` and needs no service account of
  its own. One that does gets its own, with only the rights it needs.
- A Secret is only encoded, not encrypted. Never commit one. Use what the project has: External Secrets, Sealed Secrets,
  SOPS. If it has nothing, ask.
- A `NetworkPolicy` does nothing without a network plugin that enforces it. Once all egress is denied, DNS is too: allow
  port 53 for UDP and TCP. Two entries below `from` mean "or". `namespaceSelector` and `podSelector` in **one** entry
  mean "and".

## Jobs

- A `CronJob` may start twice or not at all, and by default runs overlap. Set `concurrencyPolicy: Forbid`, and make the
  work repeatable, see `toolkit:side-effects`.
- `timeZone` (1.27) sets the zone, a `TZ=` in the schedule is refused. Set `activeDeadlineSeconds`,
  `ttlSecondsAfterFinished` and `backoffLimit`, which is 6: a job that must not repeat gets 0, and a time limit well
  above its longest run, because it would be cut off halfway.
- After a failed or evicted pod the next one can start while the old one still ends. `podReplacementPolicy: Failed`
  (stable in 1.34) waits, which a migration needs.
- A helper container next to a job keeps it from ending. As an init container with `restartPolicy: Always` (stable in
  1.33) it stops with the job.

## Old API versions

Removed were `policy/v1beta1`, `batch/v1beta1` and `autoscaling/v2beta1` in 1.25, `autoscaling/v2beta2` in 1.26. The
project Ingress NGINX gets no more security fixes since March 2026. Do not build something new on it, and tell the user
when you find it. Moving away is work of its own.

## Helm

- **YAML guesses types**: `tag: 1.10` becomes `1.1`, a commit of digits only becomes `1.23e+12`, and `on` becomes true.
  Quote in `values.yaml`, use `| quote` in the template, and `--set-string` on the command line.
- `values.schema.json` turns a misspelled or missing value into an error, for `lint` and `template` too, when it has
  `additionalProperties: false` and `required`.
- **A value that the user has to fill in stays empty and stops the rendering**, with `required "set ingress.host"
  .Values.ingress.host`. An example such as `shop.example.com` passes every check and is deployed.
- **What can differ between environments is a value**: the host, the address of the database, the size. When staging and
  production would share a database, say so and make it possible to separate them.
- `helm upgrade --reuse-values` ignores new defaults of the chart. Keep the values in files and pass them all each time.
- **`rollback` brings back manifests, not data**: no migration, no deleted volume, nothing that a hook did.
- Resources of a hook do not belong to the release and stay after `uninstall`. A `pre-upgrade` hook runs before the new
  ConfigMap and Secret exist, so it sees the old ones.
- **CRDs in `crds/` are installed once and never updated or deleted.** An update is a step of its own before the
  upgrade.
- Helm 4 renames `--atomic` to `--rollback-on-failure`. Helm 3 gets only security fixes, until 10 February 2027. Look
  which one the pipeline has before you write a flag.

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Release.Name }}-api
spec:
  replicas: {{ .Values.replicas }}
  strategy:
    rollingUpdate: {maxUnavailable: 0, maxSurge: 1}
  selector:
    matchLabels:
      app.kubernetes.io/name: api
      app.kubernetes.io/instance: {{ .Release.Name }}
  template:
    metadata:
      labels:
        app.kubernetes.io/name: api
        app.kubernetes.io/instance: {{ .Release.Name }}
      annotations:
        checksum/config: {{ include (print $.Template.BasePath "/configmap.yaml") . | sha256sum }}
    spec:
      automountServiceAccountToken: false
      terminationGracePeriodSeconds: 45
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        seccompProfile: {type: RuntimeDefault}
      containers:
        - name: api
          image: "{{ .Values.image.repository }}@{{ .Values.image.digest }}"
          envFrom:
            - configMapRef: {name: "{{ .Release.Name }}-api"}
          ports:
            - {name: http, containerPort: 8080}
          readinessProbe:
            httpGet: {path: /ready, port: http}
            timeoutSeconds: 2
          livenessProbe:
            httpGet: {path: /live, port: http}
            timeoutSeconds: 2
          lifecycle:
            preStop:
              sleep: {seconds: 5}
          resources:
            requests: {cpu: 100m, memory: 128Mi}
            limits: {memory: 256Mi}
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: {drop: [ALL]}
```

The numbers are examples: take them from a measurement.

## Kustomize

- `configMapGenerator` and `secretGenerator` add a hash to the name, so a change starts a rollout. Do not switch it off
  with `disableNameSuffixHash`.
- `commonLabels` also changes selectors, which a running Deployment refuses. Use `labels`, which leaves them alone.

## Check

`kubeconform -strict` with the version of the cluster, `helm lint --strict`, `helm template` with the values of
**every** environment, `kubectl kustomize`: all of them without a cluster. For its own resource types `kubeconform`
needs the schema, otherwise it skips them only with `-ignore-missing-schemas`, so name those as not checked. `kubectl
diff` and `kubectl apply` with `--dry-run` change nothing, but they ask the live cluster, **`--dry-run=client` too**,
and need a yes.
