# Workbook: comparison, queries, interview notes

## 1. Same incident, two tools
| Question | Datadog half | Grafana half |
|---|---|---|
| Where do I see the errors? | Logs search `source:incident-lab status:error`, log-based metric `lab.checkout.errors` | LogQL `{service_name="fake-shop"} \|= "504"`, PromQL on `shop_requests_total{status_class="5xx"}` |
| Why was checkout slow? | latency metric `lab.payment.duration` (p95) | open a trace in Tempo: the `payment.authorize` span is the long one |
| What changed? | deploy/rollback **events** on the dashboard | `RELEASE MARKER` log lines drawn as annotations, and traffic by `release` |
| The reliability goal | an **SLO object** (99.5%, 7d) + burn-rate monitor | PromQL burn rate = error ratio / 0.005, alert above 14.4 |
| Fewer false alarms | composite monitor: errors AND slow payment | (idea) alert on error ratio AND p95 together |
| Alerts as code | yes: JSON files, `apply` / `destroy` | no: created in the UI (idea: add the Grafana provider later) |
| Who gets notified | nobody (no `@handles`) | nobody (blackhole contact point) |

## 2. Queries
PromQL: error ratio `sum(rate(shop_requests_total{route="POST /checkout",status_class="5xx"}[5m])) / sum(rate(shop_requests_total{route="POST /checkout"}[5m]))`; p95 `histogram_quantile(0.95, sum by (le) (rate(shop_request_duration_milliseconds_bucket{route="POST /checkout"}[5m])))`; traffic per release `sum by (release) (rate(shop_requests_total[1m]))`.
LogQL: `{service_name="fake-shop"}`, release markers `{service_name="fake-shop"} |= "RELEASE MARKER"`.
TraceQL: `{ resource.service.name = "fake-shop" && status = error }`, slow `{ resource.service.name = "fake-shop" && duration > 2s }`.
Datadog: logs `source:incident-lab @http.status_code:[500 TO 599]`; metrics `lab.checkout.errors`, `lab.checkout.requests`, `p95:lab.payment.duration`.

## 3. SLO maths (say this in an interview)
SLO 99.5% = error budget 0.5%. Burn rate = error ratio / 0.005. A burn rate of 14.4 sustained would spend a 30-day budget in about 2 days, so it is a "page now" threshold (14.4 x 0.5% = 7.2% errors). Real setups use two windows (for example 5 minutes AND 1 hour) so a blip does not page; this lab uses one window to stay simple.

## 4. Metric names (why they look odd)
OpenTelemetry `shop.requests` becomes Prometheus `shop_requests_total`; `shop.request.duration` with unit `ms` becomes `shop_request_duration_milliseconds_*`; `service.name` becomes the `service_name` label. If Grafana shows slightly different names, use those.

## 5. Interview notes
- "I defined a Datadog setup as code (pipeline, log-based metrics, SLO, monitors, dashboard), built and removed with one command."
- "I instrumented a service with OpenTelemetry and sent traces, metrics and logs to Grafana Cloud, then used PromQL, LogQL and TraceQL to get from symptom to cause after a specific release."
- "I ran the same incident through two vendors and compared how each one detects, links to the deploy, and alerts, with no alert able to notify a real person."
- Safety: least-privilege keys, endpoint allow-lists, no redirects, volume caps, masked PII, audit chain, kill switch, destroy only touches what it created.
- Honest limits: fake data; Datadog half has no traces; Prometheus/Loki/Tempo are hosted, not self-run; the first live run may need small definition fixes.

## 6. Ideas for later
Datadog traces via an OTLP route; Grafana alerts as code; exemplars linking a metric spike to a trace; a second service with real context propagation.
