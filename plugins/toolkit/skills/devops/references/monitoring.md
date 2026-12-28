# Prometheus, Alertmanager, OpenTelemetry

What belongs into a log is in `references/logging.md` of the skill `toolkit:side-effects`.

## Metrics

- **A label has few values that are known beforehand.** Never an id, an e-mail address, a raw path or the text of an
  error: each value is a new time series that stays. For a path take the pattern of the route.
- Base units in the name, `_seconds` and `_bytes`, and `_total` for a counter. A renamed metric or label breaks
  dashboards and alerts without an error: search for it first.
- Times and sizes are a histogram. Quantiles of a summary cannot be combined over several instances.
- Give a counter with a known label its value 0 at the start. A series that begins at 1 shows no increase for the first
  error.
- A batch that ends before it is scraped stores the time of its last success, through the Pushgateway or a file. Alert
  on its age.

## Queries

- **First `rate`, then `sum`.** The other way round a restart of one instance looks like a jump.
- `histogram_quantile` needs `le` in the `by`: `histogram_quantile(0.95, sum by (le, job) (rate(x_bucket[5m])))`. An
  average of quantiles is no quantile.
- The range of `rate` covers several scrapes. With fewer than two samples in it there is no result, and since Prometheus
  3 a range as long as the interval holds only one.
- **A comparison with something that is not there gives nothing, not false**, so the alert stays silent. That happens to
  `errors / requests` while no error exists yet. Write `(errors or vector(0))` only where no labels have to match, and
  otherwise start the counter at 0.

## Alerts

- **Alert on what users notice**: errors, delay, work that is not done. A cause, such as a busy CPU, belongs on a
  dashboard.
- `for` keeps a short peak from waking somebody, `keep_firing_for` keeps an alert from flapping.
- **An alert ends when its series disappears**, which also happens when the service dies. Each scraped job has an alert
  on `up == 0`, and one on `absent(up{job="api"})` for when it is not even found any more.
- A value that changes belongs into `annotations`. In a label it makes a new alert each time, `for` starts again and
  never ends.
- Every alert that wakes somebody has a `severity`, a sentence on what is broken for whom, and a link to what to do.
- For a share of errors also ask for a minimum of requests, or one failure at night is 100 %.
- **Somebody has to notice that the monitoring itself is dead**: one alert that always fires goes to a service outside,
  which calls when it stops coming.

```yaml
groups:
  - name: api
    rules:
      - alert: ApiErrors
        expr: |
          sum by (job) (rate(http_requests_total{job="api",code=~"5.."}[5m]))
            / sum by (job) (rate(http_requests_total{job="api"}[5m])) > 0.05
          and sum by (job) (rate(http_requests_total{job="api"}[5m])) > 1
        for: 10m
        labels:
          severity: page
        annotations:
          summary: "{{ $value | humanizePercentage }} of the requests to {{ $labels.job }} fail"
          runbook_url: https://runbooks.example.com/api-errors
      - alert: ApiMissing
        expr: absent(up{job="api"}) or up{job="api"} == 0
        for: 5m
        labels:
          severity: page
        annotations:
          summary: The API cannot be scraped
          runbook_url: https://runbooks.example.com/api-missing
```

## Alertmanager

- `group_by` decides how many messages come. Group by `alertname` and the service, not by the instance. `['...']` groups
  nothing.
- The first route that matches wins, unless it has `continue: true`. The route at the top catches the rest, so its
  receiver is one that somebody reads.
- `equal` of an inhibition also counts labels that are missing on **both** sides as equal. An alert without `cluster`
  then silences others without it.
- `matchers` replaces `match` and `match_re`. Put values in double quotes.
- A silence has an end and a reason. An alert that is silenced again and again has to be changed.
- Webhook addresses and keys come from a file: `api_url_file`, `routing_key_file`.

## OpenTelemetry

- **A component that is configured but not listed in `service.pipelines` does nothing.**
- The order in the pipeline: `memory_limiter` first, then filters and sampling, then what else changes data, `batch`
  last. An exporter that can group by itself needs no `batch`. A processor that needs the origin of the data, such as
  the one for Kubernetes attributes, stands before `batch` and tail sampling.
- Names of components change: newer collectors list `otlp_grpc`, `k8s_attributes` and `load_balancing` where older ones
  have `otlp`, `k8sattributes` and `loadbalancing`. Ask the version of the project with `otelcol components`.
- `memory_limiter` needs `check_interval`, one second, and a limit below that of the container. Set `GOMEMLIMIT` to 80 %
  of the limit of the container.
- **Tail sampling needs all spans of a trace in one collector.** With several, a first layer with the load balancing
  exporter has to spread them by trace.
- Metrics that are made from spans count only what arrives there. Put them before the sampling.
- `OTEL_SERVICE_NAME` is always set, otherwise it is `unknown_service`. Name the version and
  `deployment.environment.name` too.
- By default everything is recorded, `parentbased_always_on`. A service follows the decision of the one that called it,
  so setting a rate only in the last one changes nothing.
- The queue of an exporter is in memory and lost with a restart. `sending_queue: storage: file_storage` keeps it, and
  needs a volume.
- Receivers listen on `localhost` from 0.110, so in a container nothing reaches them. Set the address on purpose, that
  of the pod, and no port to the internet.
- Attributes hold no passwords, tokens or personal data: remove them in the collector as well, with an allow-list.

```yaml
receivers:
  otlp:
    protocols:
      grpc:
        endpoint: ${env:POD_IP}:4317
processors:
  memory_limiter:
    check_interval: 1s
    limit_mib: 400
    spike_limit_mib: 100
  batch: {}
exporters:
  otlp:
    endpoint: tempo.example.com:4317
service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlp]
```

## Check

`promtool check config`, `promtool check rules`, and **`promtool test rules` with one case that fires and one that does
not**, for a missing series too. `amtool check-config`, then `amtool config routes test --config.file=... severity=page`
to see who gets it. `otelcol validate --config=...` with the distribution the project runs, because each has other
components. A new threshold is a guess until it was compared with the past weeks: give the user the query.
