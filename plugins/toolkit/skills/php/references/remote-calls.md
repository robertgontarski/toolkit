# Remote calls in PHP

The rules on retries, unknown outcomes and jobs are in the `toolkit:side-effects` skill. For Symfony
HttpClient see `symfony.md`.

- PSR-18 has no standard way to set a timeout, so configure the client and say so.
- In PSR-18, `NetworkExceptionInterface` means that no response arrived. The service may still have done
  the work, so for a write the outcome is unknown. `RequestExceptionInterface` concerns that one request.
- PSR-18 clients do not throw on 4xx and 5xx. Check the status before you read the body.
  Guzzle's own `request()` does throw, unless `http_errors` is off.
