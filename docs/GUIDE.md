# Guide: from zero to both dashboards, step by step

Plan: **Day 1** = Parts 0 to B (about 2.5 hours). **Day 2** = Parts C to E (about 1.5 hours, 16 of them waiting). Do everything before your Datadog trial ends (check its date in Plan & Usage).

## Part 0. What you need (all free)
| Need | Detail |
|---|---|
| Datadog trial account | the one you have; no card |
| Grafana Cloud Free account | new, at grafana.com, personal e-mail, no card. Do not use a work e-mail |
| Python 3.9+ and PowerShell | you have them |
| Nothing else | no Docker, no GitHub login, no Claude/API key, no cloud servers |

Secrets you will create: Datadog **API key** and **application key**; Grafana **instance ID** and **token**. Keep them in two files outside the project and outside OneDrive/Dropbox: `C:\labs-secrets\dd.env` and `C:\labs-secrets\otlab.env`. Never paste a secret in chat or a screenshot.

## Part 1. Offline first (no account touched)
```powershell
cd observability-lab
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r grafana\requirements.txt
python lab.py test          # expect two "OK" (36 + 23 tests)
python lab.py dry-run       # prints expected numbers, sends nothing
python lab.py gate; python lab.py leakcheck
python lab.py datadog plan  # preview of the Datadog objects
```
If `pip install` fails on Python 3.14, install Python 3.12 from python.org and make the venv with it.

## Part A. Datadog (about 1 hour)
1. **Keys.** Organization Settings > API Keys > New Key `lab-ingest` (32 characters). Organization Settings > Application Keys > New Key `lab-manage`; if scopes are offered tick only monitors, dashboards, SLOs (read and write), logs generate metrics, logs write pipelines (a 403 message names any you missed). Copy each once.
2. **Key file.** Create `C:\labs-secrets\dd.env` from `datadog\.env.example`. `DD_SITE` is the part of your Datadog address after `app.` (for `app.datadoghq.com` it is `datadoghq.com`).
3. In PowerShell: `$env:DD_LAB_ENV_FILE = "C:\labs-secrets\dd.env"` then `python lab.py datadog check` (must say `Config OK`).
4. **Smoke test:** `python lab.py datadog smoke`; in Datadog > Logs search `source:incident-lab run_id:smoke`.
5. **Create everything:** `python lab.py datadog apply --yes` (pipeline, 4 log-based metrics, SLO, 4 monitors, dashboard). Expect a few rejected definitions the first time (they follow Datadog's documented formats but were never run against your account). Send the error text to Claude, edit the JSON in `datadog\definitions\`, then `python lab.py datadog rebuild --yes`.
6. `python lab.py datadog status` lists what exists.

## Part B. Grafana Cloud (about 1.5 hours)
1. **Account.** grafana.com > Create free account (your e-mail or Google), confirm the e-mail, choose the **Free** plan (stop if a card is requested), create a **stack** (any name, nearest region).
2. **3 values.** In the stack open Connections > Add new connection > OpenTelemetry. Copy the **OTLP endpoint** (`https://otlp-gateway-prod-<region>.grafana.net/otlp`), the **Instance ID** (a number), and generate a **token** named `lab-otlp` (expiry about 7 days, keep the write scopes for metrics, logs, traces); copy it once (starts with `glc_`). Menu names move; use the search box for "OpenTelemetry" if needed.
3. **Key file.** `C:\labs-secrets\otlab.env` from `grafana\.env.example` (GC_OTLP_ENDPOINT, GC_INSTANCE_ID, GC_TOKEN). Then `$env:OTLAB_ENV_FILE = "C:\labs-secrets\otlab.env"` and `python lab.py grafana check`.
4. **Smoke test:** `python lab.py grafana smoke` (about 25 s). In Grafana Explore: Loki `{service_name="fake-shop"}`, Tempo `{ resource.service.name = "fake-shop" }`, Prometheus `shop_requests_total` (wait a minute, refresh).
5. **Dashboard.** Dashboards > New > Import > upload `grafana\dashboards\shop-reliability.json`, map the three data sources (your `-prom`, `-logs`, `-traces`), time range Last 45 minutes.
6. **Alerts that notify nobody (before the big run).** Alerting > Contact points > Add `lab-blackhole`, type Webhook, URL `http://127.0.0.1:9/never`. Alerting > Notification policies > Default policy > Edit > contact point `lab-blackhole` (the built-in default would e-mail you). Then Alerting > Alert rules > New (folder `lab`, every 1m, pending 2m, contact point `lab-blackhole`):
   - `[lab] Checkout SLO fast burn`: Prometheus query `(sum(rate(shop_requests_total{route="POST /checkout",status_class="5xx"}[5m])) / sum(rate(shop_requests_total{route="POST /checkout"}[5m]))) / 0.005`, threshold **above 14.4**
   - `[lab] Payment p95 slow`: query `histogram_quantile(0.95, sum by (le) (rate(shop_request_duration_milliseconds_bucket{route="POST /payments/authorize"}[5m])))`, threshold **above 1000**

## Part C. The incident, both at once (16 minutes)
Order matters: Datadog `apply` and the Grafana alert rules must already exist.
```powershell
$env:DD_LAB_ENV_FILE = "C:\labs-secrets\dd.env"; $env:OTLAB_ENV_FILE = "C:\labs-secrets\otlab.env"
python lab.py run --yes            # keep the window open; lines are tagged [datadog] / [grafana]
```
(Only Datadog's logs, not alerts, if you ever use `python lab.py datadog run --yes --backfill`: backfilled data is old, so monitors do not fire.)

## Part D. Look and take screenshots (crop e-mail, account/stack names, URLs; never a key)
Datadog: Logs (parsed fields, `[email-masked]`), the `[lab]` dashboard with deploy markers, Monitors (basic and latency fire; the tuned one only when both are bad), the SLO error budget (`python lab.py datadog status` shows monitor states; the burn-rate alert may stay green on a short run). Grafana: the imported dashboard, an Explore trace of a failed checkout (the `payment.authorize` span is the slow one), Alert rules Pending > Firing > Normal. Suggested names: `dd-01-logs`, `dd-02-dashboard`, `dd-03-monitors`, `dd-04-slo`, `gf-01-dashboard`, `gf-02-trace`, `gf-03-alert-firing`, `terminal-run`, `keys-deleted`.

## Part E. Clean up (also required before the trials end)
1. `python lab.py datadog destroy --yes`, then `python lab.py datadog status` (nothing recorded).
2. Datadog: delete both keys (Organization Settings). Grafana: Administration > Cloud access policies, delete `lab-otlp`; delete the alert rules and `lab-blackhole`; optionally delete the stack.
3. Delete `C:\labs-secrets\dd.env` and `otlab.env`. Run `python lab.py leakcheck`.
4. Before sharing the project delete `out/`, `audit/`, `.dd_state.json`, `.dd_send_state.json`, `.otlab_state.json`, `.venv/` in both halves.

## Part F. Cost safety
Datadog's trial page: "No credit card required", 14 days. Grafana's pricing page: Free plan "No credit card required" and "No charges ever", 10k active metric series, 50 GB logs and 50 GB traces per month, 3 users, 14-day retention (it does not say what happens past the limits; this lab sends a few MB and has hard caps: Datadog 3,000 lines per run, 6 sends a day, 20 total; Grafana 30 minutes, 5 requests/s, 4 runs a day, 15 total). Never add a card to either account. After Datadog's trial the paid features (logs, SLOs) simply stop; nothing is charged without a card.

## Part G. Troubleshooting
| Symptom | Fix |
|---|---|
| Datadog 401 | wrong key or `DD_SITE` does not match your account |
| Datadog 403 | the key lacks a permission or scope named in the message |
| Datadog 400 on a definition | edit the JSON, `python lab.py datadog rebuild --yes` |
| Datadog 409 | an object with that name exists; it is not touched |
| Datadog `REFUSED` on destroy | the live object lost its `[lab]` marker; delete it by hand if it is yours |
| `CONFIG PROBLEM` (either) | copy the value exactly (Grafana endpoint must end in `/otlp`) |
| Grafana empty after the run | wait 2 minutes, time range Last 45m, check the 3 values belong to one stack |
| Grafana "Transient error ... 401" in the terminal | wrong instance ID or token |
| Panel "No data" | Explore metric browser: copy the real metric name (units change the suffix) |
| Alert stays Normal | needs about 2 minutes of incident data; check the query returns a number in Explore |
| `python lab.py test` import error | `pip install -r grafana\requirements.txt` |
| `Daily limit reached` | try tomorrow |
