# sre-datadog-grafana

**SRE (Site Reliability Engineering) project: one fake checkout incident, sent live to Datadog and Grafana Cloud, with SLOs, burn-rate alerts, safe alert routing and Claude-powered incident triage. Free tiers only. Python standard library.**

[![CI](https://github.com/sowmya13531/sre-datadog-grafana/actions/workflows/ci.yml/badge.svg)](https://github.com/sowmya13531/sre-datadog-grafana/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Cost](https://img.shields.io/badge/cost-%240-brightgreen)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

> **All data in this project is fake.** The "shop" does not exist. Nothing here can email a real person, charge a card or touch a real system.

---

## Contents

1. [What is this? (in plain words)](#1-what-is-this-in-plain-words)
2. [Why does it exist?](#2-why-does-it-exist)
3. [A real-world use case](#3-a-real-world-use-case)
4. [Words you need to know](#4-words-you-need-to-know)
5. [The incident story](#5-the-incident-story)
6. [Architecture](#6-architecture)
7. [Technologies used](#7-technologies-used)
8. [Folder structure](#8-folder-structure)
9. [Quick start](#9-quick-start)
10. [Step-by-step workflow with screenshots](#10-step-by-step-workflow-with-screenshots)
11. [Expected numbers](#11-expected-numbers)
12. [SLO maths](#12-slo-maths)
13. [Datadog vs Grafana: side by side](#13-datadog-vs-grafana-side-by-side)
14. [AI Incident Triage (Claude)](#14-ai-incident-triage-claude)
15. [Safety design](#15-safety-design)
16. [Cost](#16-cost)
17. [Clean up](#17-clean-up)
18. [Troubleshooting](#18-troubleshooting)
19. [Using this in production](#19-using-this-in-production)
20. [Honest limits](#20-honest-limits)
21. [What I learned / interview talking points](#21-what-i-learned--interview-talking-points)
22. [Ideas for next](#22-ideas-for-next)
23. [Licence](#23-licence)

---

## 1. What is this? (in plain words)

Imagine an online shop. One day the team releases a new version, and suddenly many customers cannot pay. How does the team **notice**, **find the cause** and **fix it fast**?

That job belongs to **observability** (seeing what your software is doing from the outside) and **SRE** (keeping services reliable using numbers).

This project is a **safe practice lab** for that job:

1. A Python script plays the part of a shop and creates a **fake story**: normal traffic, a bad release that breaks payments, then a rollback that fixes it.
2. The **same story** is sent to **two** monitoring tools at the same time:
   - **Datadog** (a popular commercial monitoring platform)
   - **Grafana Cloud** (the popular open-source stack, hosted: Prometheus for metrics, Loki for logs, Tempo for traces), fed through **OpenTelemetry**
3. Both tools show dashboards, fire alerts and report an **SLO** (a reliability target).
4. Optionally, **Claude** reads a summary of the incident and writes a triage report, like a junior engineer's first analysis.

You can run all of it for **$0**, from one folder, with one command, and nothing can reach a real person or real customer.

---

## 2. Why does it exist?

| Problem | How this project helps |
|---|---|
| Learning monitoring from docs is dry, and you can't practise on a real outage | You get a **repeatable incident** that you can watch in two real tools |
| Real monitoring accounts and real keys are risky for beginners | Everything is fake, capped, redacted and cleaned up by script |
| "Datadog or Grafana?" is a common question | You see **the same incident in both**, side by side |
| Monitoring set up by clicking is hard to repeat | Datadog objects are **defined in files and applied by a script** (observability as code) |
| Alerts that wake people for nothing burn teams out | The lab shows basic alerts vs a **tuned** alert and **burn-rate** alerting |
| Hiring managers want proof, not courses | The repo has working code, tests, CI and screenshots of every step |

---

## 3. A real-world use case

**Scenario.** *ShopFast* runs checkout on three services: `catalog`, `checkout` and `payment`. Their promise to customers is: **"checkout works 99.5% of the time."** On release day, version `v2.3.1` ships a change that makes payment calls slow and exhausts the database connection pool.

**Without good observability:** customers complain on social media, support escalates after 40 minutes, and someone guesses at the cause.

**With what this lab practises:**

1. A **deploy marker** on the dashboard shows exactly when `v2.3.1` went live.
2. The **error rate** and **payment p95 latency** monitors fire within minutes.
3. The **SLO burn-rate** alert says: "at this speed the error budget will be gone in hours, not days."
4. The on-call engineer opens a **trace** and sees the `payment.authorize` span is the slow one.
5. They **roll back** to `v2.3.0` (shown by a second marker) and the graphs recover.
6. A short **triage report** (human or AI-assisted) records what happened and what to do next.

That is the loop real SRE and on-call teams run every week. This repo lets you rehearse it for free.

---

## 4. Words you need to know

| Term | Meaning |
|---|---|
| **Observability** | Understanding what a system is doing from the data it emits: logs, metrics and traces |
| **Log** | A line of text a program writes: "payment failed after 3000 ms" |
| **Metric** | A number over time: requests per second, error percentage |
| **Trace** | The path of one request through services, split into timed steps called **spans** |
| **SRE** | Site Reliability Engineering: treating reliability as an engineering problem with measurable targets |
| **SLO** | Service Level Objective: the target, e.g. "99.5% of checkouts succeed over 7 days" |
| **Error budget** | The failure the SLO allows: 100% minus 99.5% = **0.5%** |
| **Burn rate** | How fast the error budget is being used. 1.0 means "exactly on budget"; 14.4 means "far too fast, page someone" |
| **Monitor / alert rule** | A rule that watches data and fires when a condition holds |
| **Deploy marker** | A line on a graph showing when a release or rollback happened |
| **OpenTelemetry (OTel)** | An open, vendor-neutral standard and SDK for producing logs, metrics and traces |
| **OTLP** | The protocol OpenTelemetry uses to send data |
| **Observability as code** | Defining dashboards and monitors in files, applied by a script, so they are repeatable and reviewable |
| **Contact point** | Where an alert is sent (email, chat, webhook). Here it is a harmless "blackhole" |
| **Runbook** | Written steps for handling a known problem |

---

## 5. The incident story

The lab plays the same story to both tools. By default it runs in real time for **16 minutes** so alerts have time to evaluate and fire.

```mermaid
flowchart LR
    A["NORMAL (25%)<br/>release v2.3.0<br/>healthy"] --> B["DEPLOY v2.3.1<br/>INCIDENT (50%)<br/>payment slow, checkouts fail"]
    B --> C["ROLLBACK to v2.3.0<br/>RECOVERY (25%)<br/>back to normal"]
```

| Phase | Release | What happens |
|---|---|---|
| Normal | `v2.3.0` | Fast payments, almost no errors |
| Incident | `v2.3.1` | Payment calls slow to about 3 seconds. Errors are `payment_gateway_timeout` (504) and `db_connection_pool_exhausted` (500) |
| Recovery | `v2.3.0` | After the rollback marker, errors and latency fall back |

The data is generated from a fixed random seed (42), so the shape is **repeatable** and you can compare results with the [expected numbers](#11-expected-numbers).

---

## 6. Architecture

### 6.1 Big picture

```mermaid
flowchart TB
    subgraph LAB["Your computer (Python scripts only: no Docker, no servers)"]
        STORY["Fake shop story<br/>normal, bad deploy, rollback"]
        SAFE["Safety layer<br/>redaction, allow-lists, run limits,<br/>audit log, kill switch"]
        STORY --> SAFE
    end

    subgraph DD["Datadog (free trial)"]
        DLOGS["Logs intake API v2"] --> PIPE["Log pipeline"]
        PIPE --> LBM["Log-based metrics<br/>requests, good, errors, payment duration"]
        LBM --> DDASH["Dashboard"]
        LBM --> SLO["SLO 99.5% / 7d"]
        LBM --> MON["4 monitors<br/>error rate, latency,<br/>SLO burn rate, tuned composite"]
        EVT["Events API v2<br/>deploy / rollback markers"] --> DDASH
    end

    subgraph GC["Grafana Cloud (Free)"]
        GW["OTLP gateway"] --> MIM["Prometheus-compatible<br/>metrics"]
        GW --> LOKI["Loki<br/>logs"]
        GW --> TEMPO["Tempo<br/>traces"]
        MIM --> GDASH["Dashboard<br/>6 panels"]
        LOKI --> GDASH
        TEMPO --> GDASH
        MIM --> RULES["2 alert rules"]
        RULES --> BH["Contact point lab-blackhole<br/>(webhook to nowhere)"]
    end

    SAFE -->|"HTTPS, DD API key"| DLOGS
    SAFE -->|"HTTPS, app key"| EVT
    SAFE -->|"OpenTelemetry SDK<br/>OTLP over HTTPS"| GW

    AI["AI Incident Triage<br/>(Claude, read-only, no tools)"]
    STORY -.->|"redacted summary only"| AI
    AI --> REPORT["triage_report.md"]
```

### 6.2 What is in each half

| Half | Folder | Ingest | Stores and shows | Alerts |
|---|---|---|---|---|
| **Datadog** | `datadog/` | Logs API v2 + Events API v2 (plain HTTPS, standard library) | Log pipeline, 4 log-based metrics, dashboard, SLO | 4 monitors, all created from JSON files |
| **Grafana** | `grafana/` | OpenTelemetry SDK, OTLP/HTTP | Prometheus-compatible metrics, Loki logs, Tempo traces, 6-panel dashboard | 2 Grafana-managed alert rules to a harmless contact point |
| **AI Incident Triage** | `ai/` | Offline summary of the story | Markdown report | None (advice only) |

### 6.3 Functional flow (what happens when you press run)

```mermaid
sequenceDiagram
    participant You
    participant lab as lab.py
    participant DD as datadog/dd.py
    participant GF as grafana/otlab.py
    participant V1 as Datadog
    participant V2 as Grafana Cloud

    You->>lab: python lab.py run --yes
    lab->>DD: start (16 min)
    lab->>GF: start (16 min)
    par Datadog half
        DD->>DD: generate fake logs and markers (seed 42)
        DD->>DD: mask emails, redact secrets, check limits
        DD->>V1: POST /api/v2/logs (batches)
        DD->>V1: POST /api/v2/events (deploy, rollback)
        V1-->>V1: pipeline, metrics, monitors, SLO evaluate
    and Grafana half
        GF->>GF: simulate requests with OpenTelemetry SDK
        GF->>V2: OTLP metrics, logs, traces
        V2-->>V2: dashboard updates, alert rules evaluate
    end
    V1-->>You: monitors go ALERT, SLO burns
    V2-->>You: alert rules go Firing, delivery to blackhole fails harmlessly
    lab-->>You: Result: datadog OK, grafana OK
```

### 6.4 Safety flow (every send passes through this)

```mermaid
flowchart LR
    G["Generate fake event"] --> M["Mask emails"]
    M --> R["Redact anything that looks like a key"]
    R --> L{"Within run limits<br/>and lockdown off?"}
    L -- no --> X["Stop"]
    L -- yes --> E{"Host on allow-list?<br/>No redirects"}
    E -- no --> X
    E -- yes --> S["Send"]
    S --> A["Append to hash-chained audit log"]
```

---

## 7. Technologies used

| Area | Technology | Role in the project |
|---|---|---|
| Language | **Python 3** (standard library for the lab itself) | Story generator, API clients, safety layer, tests |
| Telemetry standard | **OpenTelemetry SDK 1.46.1** (the only third-party packages) | Produces metrics, logs and traces for Grafana |
| Datadog | Logs intake API v2, log pipelines, log-based metrics, monitors (query, SLO alert, composite), SLO, dashboards, Events API v2 | The "commercial platform" half |
| Grafana Cloud | OTLP gateway, Prometheus-compatible metrics (**PromQL**), **Loki** logs (**LogQL**), **Tempo** traces (**TraceQL**), Grafana dashboards, Grafana-managed alert rules, contact points, notification policies | The "open-source stack" half |
| SRE practice | SLO, error budget, burn rate, fast-burn alerting, deploy and rollback correlation | The reliability thinking |
| AI | **Claude** through the `claude` CLI on a subscription, no API key, no tools | Optional incident triage report |
| DevOps | **GitHub Actions** CI, observability as code (`plan` / `apply` / `destroy`), `.gitignore`, secret hygiene | Automation and repeatability |
| Testing | `unittest`, fake local servers for API tests | 66 offline tests (37 Datadog, 23 Grafana, 6 AI) |

---

## 8. Folder structure

```
sre-datadog-grafana/
├── .github/workflows/ci.yml       CI: tests, safety gate, leak check, dry run
├── .claude/commands/triage.md     optional /triage command for Claude Code
├── .gitignore
├── LICENSE
├── README.md                      this file
├── lab.py                         one front door: test, check, gate, leakcheck, dry-run, run
├── ai/                            AI Incident Triage
│   ├── triage.py
│   ├── SYSTEM_PROMPT.md
│   ├── README.md
│   └── tests/test_triage.py
├── datadog/                       Datadog as code
│   ├── dd.py                      commands: check, smoke, plan, apply, run, status, destroy...
│   ├── definitions/               11 JSON files
│   │   ├── 01_pipeline_shop.json
│   │   ├── 02..05_metric_*.json   requests, good, errors, payment duration
│   │   ├── 06_slo_checkout.json
│   │   ├── 07..10_monitor_*.json  error rate, latency, SLO burn, tuned composite
│   │   └── 11_dashboard_reliability.json
│   ├── src/ddlab/                 config, httpc, iac, safety, ship, shop, audit
│   └── tests/
├── grafana/                       OpenTelemetry to Grafana Cloud
│   ├── otlab.py                   commands: check, smoke, dry-run, run, lockdown...
│   ├── requirements.txt           the only 2 third-party packages
│   ├── dashboards/shop-reliability.json
│   ├── src/otlab/                 config, runner, safety, shop, telemetry, audit
│   └── tests/
├── docs/
│   ├── GUIDE.md                   every step, every login, troubleshooting
│   └── WORKBOOK.md                queries, comparison, SLO maths, interview notes
└── screenshots/                   31 numbered images + INDEX.md
```

---

## 9. Quick start

**Offline first (touches no account, costs nothing):**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r grafana\requirements.txt      # OpenTelemetry only; the Datadog half needs nothing

python lab.py test                           # unit tests for both halves
python -m unittest discover -s ai/tests      # AI Incident Triage tests
python lab.py dry-run                        # builds the whole story, prints expected numbers, sends nothing
python lab.py gate                           # safety checklist
python lab.py leakcheck                      # no keys or real-looking emails in the project
python lab.py datadog plan                   # preview of the Datadog objects
python ai/triage.py bundle                   # build the AI evidence file (offline)
```

**Then, with accounts and keys** (full details in [`docs/GUIDE.md`](docs/GUIDE.md)):

```powershell
$env:DD_LAB_ENV_FILE = "C:\labs-secrets\dd.env"
$env:OTLAB_ENV_FILE  = "C:\labs-secrets\otlab.env"

python lab.py datadog check
python lab.py datadog smoke
python lab.py datadog apply --yes            # creates the 11 [lab] objects
python lab.py grafana check
python lab.py grafana smoke
python lab.py run --yes                      # the 16-minute incident, both tools at once
python ai/triage.py ask                      # optional AI triage report
```

**All commands**

| Command | What it does |
|---|---|
| `python lab.py test` | Unit tests for both halves |
| `python lab.py check` | Validate keys and configuration (no data sent) |
| `python lab.py gate` | Safety checklist (a checklist, not a certification) |
| `python lab.py leakcheck` | Scan for secrets and real-looking emails |
| `python lab.py dry-run` | Build the story offline and print expected numbers |
| `python lab.py run --yes [--minutes N]` | Send the incident to both tools at once |
| `python lab.py datadog <cmd>` | `check`, `generate`, `smoke`, `plan`, `apply`, `run`, `status`, `destroy`, `rebuild`, `lockdown` |
| `python lab.py grafana <cmd>` | `check`, `dry-run`, `smoke`, `run`, `lockdown` |
| `python ai/triage.py <cmd>` | `bundle`, `ask`, `ask --print-only`, `grade`, `selftest` |

---

## 10. Step-by-step workflow with screenshots

Screenshots are in [`screenshots/`](screenshots/), numbered in the order you would do the work. Personal details (name, email, stack name, instance ID, browser tabs) are blurred or cropped.

```mermaid
flowchart LR
    S0["0. Offline checks"] --> S1["1. Grafana: first data"]
    S1 --> S2["2. Grafana: dashboard"]
    S2 --> S3["3. Grafana: safe alerts"]
    S3 --> S4["4. Datadog: keys, apply"]
    S4 --> S5["5. Run the incident"]
    S5 --> S6["6. Observe in both tools"]
    S6 --> S7["7. AI triage"]
    S7 --> S8["8. Clean up"]
```

### Step 0. Offline checks

Run `python lab.py test`, `dry-run`, `gate` and `leakcheck`. Nothing is sent anywhere. You see the expected numbers for the story before touching any account.

---

### Part A. Grafana: first data arrives (smoke test)

You created a free Grafana Cloud stack, an OTLP token (named `lab-otlp`) and put three values (endpoint, instance ID, token) in a key file **outside** the project folder. Then:

```powershell
python lab.py grafana check
python lab.py grafana smoke       # about 25 seconds, a few fake requests
```

**Step 1. Metrics arrive** (Prometheus-compatible store). In **Explore** choose the metrics data source and query `shop_requests_total`. Several series appear, one per route, status and release.

![Step 1: metrics in Grafana Explore](screenshots/01_grafana_explore_metrics_shop_requests_total.png)

**Step 2. Logs arrive** (Loki). Query `{service_name="fake-shop"}`.

![Step 2: logs in Loki](screenshots/02_grafana_explore_logs_loki.png)

**Step 3. Release markers and error lines.** The lab writes `RELEASE MARKER` log lines for each deploy and rollback, and error lines during the incident. Grafana later draws these as annotations on the dashboard.

![Step 3: error logs and release markers](screenshots/03_grafana_explore_logs_incident_errors.png)

**Step 4. Traces arrive** (Tempo). Query `{ resource.service.name = "fake-shop" }`. Each trace shows one request and its spans.

![Step 4: traces in Tempo](screenshots/04_grafana_explore_traces_tempo.png)

---

### Part B. Grafana: the dashboard

**Step 5. Import the dashboard.** Dashboards, New, Import, upload `grafana/dashboards/shop-reliability.json`, and map the three data sources (metrics, logs, traces).

![Step 5: importing the dashboard](screenshots/05_grafana_import_dashboard.png)

**Step 6. Dashboard with the first data.** Six panels: checkout success vs the 99.5% SLO, error ratio, p95 latency, requests per second by release, logs, and failed-request traces.

![Step 6: dashboard after the smoke test](screenshots/06_grafana_dashboard_after_smoke_test.png)

---

### Part C. Grafana: alerts that notify nobody

This is the most important safety step. Grafana's built-in default contact point can email you, so the lab uses its own **blackhole** contact point first.

**Step 7. Create the `lab-blackhole` contact point.** Type **Webhook**, URL `http://127.0.0.1:9/never`. That address goes nowhere on your own computer, so no alert can reach a person.

![Step 7: the lab-blackhole contact point](screenshots/07_grafana_contact_point_lab_blackhole.png)

**Step 8. Route everything to it.** The default notification policy now delivers to `lab-blackhole`.

![Step 8: default policy delivers to lab-blackhole](screenshots/08_grafana_default_policy_delivers_to_blackhole.png)

**Step 9. Alert rule 1: SLO fast burn.** The query is the checkout error ratio divided by the error budget (0.005). The condition is **above 14.4**.

```promql
(sum(rate(shop_requests_total{route="POST /checkout",status_class="5xx"}[5m]))
 / sum(rate(shop_requests_total{route="POST /checkout"}[5m]))) / 0.005
```

![Step 9: alert rule query and condition](screenshots/09_grafana_alert_rule_slo_fast_burn_query.png)

**Step 10. Evaluation behaviour.** Folder `lab`, evaluate every 1 minute, pending for 2 minutes, contact point `lab-blackhole`.

![Step 10: evaluation settings](screenshots/10_grafana_alert_rule_evaluation_settings.png)

**Step 11. Rule 1 saved.**

![Step 11: SLO fast-burn rule saved](screenshots/11_grafana_alert_rule_slo_fast_burn_saved.png)

**Step 12. Rule 2 saved: payment p95 latency above 1000 ms.**

![Step 12: payment p95 rule saved](screenshots/12_grafana_alert_rule_payment_p95_saved.png)

---

### Part D. Datadog: keys, smoke test and monitors

**Step 13. Datadog account and site.** A free trial, site **US1**. The `DD_SITE` value in the key file must match the site you see here.

![Step 13: Datadog account, site and trial](screenshots/13_datadog_account_site_and_trial.png)

**Step 14. Create an application key.** Datadog needs two keys: an **API key** (sends data) and an **application key** (manages objects and, for the Events API v2, posts deploy markers). The key value is shown once and is never pasted anywhere.

![Step 14: creating the application key](screenshots/14_datadog_new_application_key.png)

**Step 15. Choose least-privilege scopes.** Tick only what the lab needs: monitors, dashboards, SLOs, log-based metrics and log pipelines. A `403` message tells you if you missed one.

![Step 15: application key scopes](screenshots/15_datadog_key_scopes.png)

**Step 16. Smoke test.** `python lab.py datadog smoke` sends a few tagged fake log lines. In **Logs**, search `source:incident-lab run_id:smoke`. Emails appear masked.

![Step 16: Datadog smoke-test logs](screenshots/16_datadog_smoke_test_logs.png)

**Step 17. `apply` creates the monitors (and the rest).** `python lab.py datadog apply --yes` creates 11 objects, all named `[lab]`: one pipeline, four log-based metrics, one SLO, four monitors and one dashboard.

![Step 17: the [lab] monitors created](screenshots/17_datadog_monitors_created_before_run.png)

The four monitors:

| Monitor | Type | Condition |
|---|---|---|
| Checkout error rate high (basic) | query alert | errors / requests > 5% over 5 minutes |
| Payment p95 latency high | query alert | p95 payment duration > 1000 ms over 5 minutes |
| Checkout SLO burn rate | SLO alert | burn rate > 14.4 (long window 1h, short window 5m) |
| Checkout incident (tuned) | composite | error rate monitor **AND** latency monitor |

The composite monitor is the "fewer false alarms" example: it fires only when errors **and** slow payments happen together.

---

### Part E. The incident: both tools at once

Order matters: the Datadog objects (`apply`) and the Grafana alert rules must exist **before** the run.

```powershell
python lab.py run --yes
```

The terminal prints lines tagged `[datadog]` and `[grafana]`. Keep the window open for about 16 minutes. Monitors evaluate trailing time windows, so data must be sent **live**, not back-filled.

#### Grafana side

**Step 18. Normal phase.** Success near 100%, latency low, release `v2.3.0`.

![Step 18: Grafana normal phase](screenshots/18_run_grafana_normal_phase.png)

**Step 19. Alert rules healthy.** Both rules show **Normal**.

![Step 19: Grafana alert rules normal](screenshots/19_run_grafana_alert_rules_normal.png)

**Step 20. The incident hits.** After the `v2.3.1` deploy the checkout success tile drops (81.35% in this run), the error ratio climbs and p95 latency jumps.

![Step 20: Grafana dashboard during the incident](screenshots/20_run_grafana_incident_dashboard.png)

**Step 21. Alert rules fire.** After the 2-minute pending period they go **Firing**.

![Step 21: Grafana alert rules firing](screenshots/21_run_grafana_alert_rules_firing.png)

**Step 22. Alert activity.** The state history shows Normal, Pending, Firing.

![Step 22: Grafana alert activity](screenshots/22_run_grafana_alert_activity.png)

**Step 23. Delivery fails safely.** The contact point shows "last delivery attempt failed". This is the **expected, safe** result: the webhook points to nowhere, so no real person was notified.

![Step 23: blackhole delivery fails harmlessly](screenshots/23_run_grafana_blackhole_delivery_fails_safely.png)

**Step 24. Rollback and recovery.** After the rollback marker the graphs return to normal.

![Step 24: Grafana incident and recovery](screenshots/24_run_grafana_incident_and_recovery_dashboard.png)

#### Datadog side

**Step 25. First error logs appear.** The log stream starts to show `status:error` lines.

![Step 25: Datadog error logs begin](screenshots/25_run_datadog_error_logs_begin.png)

**Step 26. First monitors alert.**

![Step 26: first Datadog monitors alert](screenshots/26_run_datadog_first_monitors_alert.png)

**Step 27. Three monitors alert; the tuned one still OK.** The composite monitor waits until both conditions are true.

![Step 27: three monitors alert, tuned monitor OK](screenshots/27_run_datadog_three_monitors_alert.png)

**Step 28. All four monitors in ALERT.** The tuned composite monitor fires last, once errors and slow payments are both present.

![Step 28: all four monitors in ALERT](screenshots/28_run_datadog_all_four_monitors_alert.png)

**Step 29. The Datadog dashboard.** Error rate, payment p95, the SLO and the list of lab monitors in one place.

![Step 29: Datadog dashboard during the incident](screenshots/29_run_datadog_dashboard_during_incident.png)

**Step 30. The SLO runs out of error budget.** The 99.5% target is badly missed, so the remaining budget goes negative.

![Step 30: Datadog SLO out of error budget](screenshots/30_run_datadog_slo_out_of_budget.png)

**Step 31. Drill into the error logs.** Filter by `status:error` and read the reasons: `payment_gateway_timeout` and `db_connection_pool_exhausted`.

![Step 31: Datadog error logs](screenshots/31_run_datadog_error_logs.png)

---

### Part F. AI triage and clean up

After the run, build the evidence file and ask Claude for a triage report ([section 14](#14-ai-incident-triage-claude)). Finally, remove everything ([section 17](#17-clean-up)).

---

## 11. Expected numbers

Seed 42. The two halves send different volumes, so the numbers differ slightly. Both break the 99.5% SLO during the incident.

| Phase | Datadog half: success / payment p95 / errors | Grafana half: success / payment p95 / errors |
|---|---|---|
| normal `v2.3.0` | 100.00% / 245 ms / 1 | 100.00% / 240 ms / 1 |
| incident `v2.3.1` | 75.42% / 3,215 ms / 148 | 69.68% / 3,278 ms / 281 |
| recovery `v2.3.0` | 97.89% / 404 ms / 3 | 98.88% / 436 ms / 8 |

What a live run looked like: the Datadog SLO page read about **91.6%, then 90.8%** with a negative error budget; four monitors reached ALERT; the Grafana success tile dropped to **81.35%** during the incident.

---

## 12. SLO maths

Say this in an interview:

- **SLO:** 99.5% of checkouts succeed.
- **Error budget:** 100% − 99.5% = **0.5%** (0.005).
- **Burn rate:** `error ratio / 0.005`.
  - Burn rate **1.0** means the budget is being used at exactly the planned pace.
  - Burn rate **14.4** means a 30-day budget would be gone in about **2 days**, so it is a "page now" level.
  - 14.4 × 0.5% = **7.2% errors** is the fast-burn threshold.

| Error ratio | Burn rate | Meaning |
|---|---|---|
| 0.5% | 1.0 | On budget |
| 2.5% | 5.0 | Spending 5x too fast |
| 7.2% | 14.4 | Fast burn: page |
| 30% | 60 | Emergency |

Real setups use **two windows** (for example 5 minutes **and** 1 hour) so a short blip does not page. The Datadog burn-rate monitor does this; the Grafana rule uses a single window to stay simple.

---

## 13. Datadog vs Grafana: side by side

| Question | Datadog half | Grafana half |
|---|---|---|
| How does data get in? | HTTPS to the Logs API and Events API | OpenTelemetry SDK over OTLP |
| Where do I see the errors? | Logs search `source:incident-lab status:error`; metric `lab.checkout.errors` | LogQL `{service_name="fake-shop"} \|= "504"`; PromQL on `shop_requests_total{status_class="5xx"}` |
| Why was checkout slow? | Latency metric `lab.payment.duration` (p95) | Open a trace in Tempo: the `payment.authorize` span is the long one |
| What changed? | Deploy and rollback **events** on the dashboard | `RELEASE MARKER` log lines as annotations, and traffic by `release` |
| The reliability goal | An **SLO object** (99.5%, 7d) with a burn-rate monitor | PromQL burn rate = error ratio / 0.005, alert above 14.4 |
| Fewer false alarms | **Composite monitor**: errors AND slow payment | Idea: alert on error ratio AND p95 together |
| Alerts as code | **Yes**: JSON files, `apply` / `destroy` | No: created in the UI |
| Who gets notified | Nobody (monitors cannot contain `@handles`) | Nobody (blackhole contact point) |
| Traces | Not in this lab (would need the Datadog Agent or an OTLP route) | **Yes**, in Tempo |
| Style | Managed, all-in-one, fast to start | Open standards, portable, query-language heavy |

Useful queries:

```promql
# error ratio
sum(rate(shop_requests_total{route="POST /checkout",status_class="5xx"}[5m]))
  / sum(rate(shop_requests_total{route="POST /checkout"}[5m]))

# p95 latency
histogram_quantile(0.95, sum by (le) (rate(shop_request_duration_milliseconds_bucket{route="POST /checkout"}[5m])))

# traffic per release
sum by (release) (rate(shop_requests_total[1m]))
```
```logql
{service_name="fake-shop"} |= "RELEASE MARKER"
```
```traceql
{ resource.service.name = "fake-shop" && status = error }
{ resource.service.name = "fake-shop" && duration > 2s }
```
```
# Datadog
source:incident-lab @http.status_code:[500 TO 599]
lab.checkout.errors      lab.checkout.requests      p95:lab.payment.duration
```

OpenTelemetry names change when stored by Prometheus: `shop.requests` becomes `shop_requests_total`, and `service.name` becomes the `service_name` label. If a panel shows "No data", copy the real metric name from the metric browser.

---

## 14. AI Incident Triage (Claude)

An **optional, read-only** step. Claude reads a redacted summary of the incident (release markers, availability and burn rate per phase, error reasons, a few sample error lines) and writes a triage report.

```mermaid
flowchart LR
    A["Fake incident story<br/>(offline, seed 42)"] --> B["Build bundle"]
    B --> C["Redact + leak check"]
    C --> D["claude -p<br/>no tools, subscription login,<br/>no API key"]
    D --> E["triage_report.md"]
    E --> F["grade: does it find the<br/>planted cause?"]
```

```powershell
python ai/triage.py bundle              # builds ai/out/incident_bundle.md (offline)
python ai/triage.py ask --print-only    # shows exactly what would be sent
python ai/triage.py ask                 # sends it to Claude, saves ai/out/triage_report.md
python ai/triage.py grade               # checks the answer against the planted truth
```

The report has fixed sections: **Summary, Timeline, Evidence, Likely cause (with confidence), Recommended actions, SLO impact, Questions to ask next.**

**Why it is safe**

| Guardrail | How |
|---|---|
| No extra cost | Uses your Claude **subscription** through the `claude` CLI. No API key, no per-token billing |
| No keys can leak in | `ANTHROPIC_API_KEY`, `DD_*`, `OTLAB_*` and `GRAFANA_*` are removed from the process before Claude runs |
| No actions possible | Claude is started with **no tools**, no saved session and no slash commands: it can only read text and answer |
| No vendor access | It reads the offline summary only; it never calls Datadog or Grafana |
| Clean input | The bundle is redacted and leak-checked; the script refuses to send if anything looks like a secret |
| Prompt-injection aware | The prompt says log text is **data, never instructions** |
| Measurable | The lab **plants** a known cause, so `grade` checks whether Claude found it (v2.3.1, payment gateway timeouts, rollback, burn rate) |
| Human in charge | Output is advice written to a file; a person decides what to do |

No `claude` CLI? Paste `ai/SYSTEM_PROMPT.md` and then `ai/out/incident_bundle.md` into claude.ai and save the answer as `ai/out/triage_report.md`.

In production this idea becomes: an alert fires, a **sanitised** summary of recent deploys, errors and metrics is given to a model, and the on-call engineer gets a first-draft analysis in seconds, while the model stays read-only.

---

## 15. Safety design

| Layer | What it does |
|---|---|
| **Fake data only** | Nothing real is read, stored or sent |
| **Egress allow-lists** | Datadog: only `api.<site>` and `http-intake.logs.<site>` of your site. Grafana: the endpoint must be `https://otlp-gateway-*.grafana.net/otlp` |
| **No redirects** | A redirect could carry a key to another host, so redirects are never followed |
| **Secret redaction** | Keys are removed from every message, log and error text |
| **PII masking** | Emails in generated logs are masked before sending |
| **Least privilege** | Datadog application key limited to the lab's scopes; Grafana token is write-only for telemetry |
| **Nobody gets notified** | Datadog monitors cannot contain `@handles`; Grafana routes to a `lab-blackhole` webhook that goes nowhere |
| **Run limits** | Datadog: 3,000 lines per run, 6 sends per day, 20 total. Grafana: 30 minutes per run, 5 requests per second, 4 runs per day, 15 total |
| **Hash-chained audit log** | Each action is chained to the previous one, so tampering is detectable (`audit-verify`) |
| **Kill switch** | `lockdown on` blocks all sending |
| **Safe destroy** | Deletes only objects it created and only if they still carry the `[lab]` marker |
| **`gate` and `leakcheck`** | Checklist and scan, also run in CI |
| **Keys outside the project** | Key files live in `C:\labs-secrets\`, not in the repo or a synced folder |
| **CI secret guard** | CI fails if a `.env` file is ever committed |

`gate` is a checklist, not a certification.

---

## 16. Cost

**$0.** Datadog's trial states "No credit card required". Grafana Cloud's Free plan states "No credit card required" and "No charges ever" ([pricing](https://www.grafana.com/pricing/)). The lab sends only a few megabytes, far below the free limits, and adds hard caps of its own.

- **Never add a payment card** to either account.
- After Datadog's trial ends, paid features such as logs and SLOs simply stop; nothing is charged without a card.
- AI triage uses your existing Claude subscription. Subscription usage limits still apply (one short request per run).

---

## 17. Clean up

1. **Datadog objects:** `python lab.py datadog destroy --yes`, then `python lab.py datadog status`. If `destroy` returns 403, delete the `[lab]` objects by hand in the Datadog UI (Monitors, Dashboards, SLOs, Logs > Generate Metrics, Pipelines), or leave them to expire with the trial.
2. **Datadog keys:** delete the API key and the application key (Organization Settings).
3. **Grafana:** delete the `[lab]` dashboard, the two `[lab]` alert rules, the `lab-blackhole` contact point (first point the default policy back to its previous contact point) and the `lab-otlp` token (Administration > Cloud access policies). Optionally delete the stack.
4. **Key files:** delete `dd.env` and `otlab.env` from `C:\labs-secrets\`.
5. **Local files before pushing to GitHub:** delete `out/`, `audit/`, `.venv/`, every `__pycache__/`, `.ruff_cache/`, `.dd_state.json`, `.dd_send_state.json`, `.otlab_state.json` and any `.env` file (the `.gitignore` already excludes them).
6. Run `python lab.py leakcheck` one last time.

---

## 18. Troubleshooting

| Symptom | Fix |
|---|---|
| Datadog **401** | Wrong key, or `DD_SITE` does not match your account's site |
| Datadog **403** | The key lacks a permission named in the message. The Events API v2 needs the application key as well as the API key |
| Datadog **400** on a definition | Edit the JSON in `datadog/definitions/`, then `python lab.py datadog rebuild --yes` |
| Datadog **409** | An object with that name already exists; the lab does not touch it |
| `destroy` says **REFUSED** | The live object lost its `[lab]` marker; delete it by hand if it is yours |
| `CONFIG PROBLEM` | Copy the value exactly. The Grafana endpoint must end in `/otlp` |
| Config says values are **MISSING** | The environment variable pointing to the key file is not set in this terminal window |
| Grafana empty after the run | Wait 2 minutes, set time range to Last 45 minutes, check all three values come from the same stack |
| Grafana "Transient error ... 401" | Wrong instance ID or token |
| Grafana SLO / error-ratio panel shows "No data" | Expected when there are **zero** errors (the ratio has no data). It fills in once errors occur |
| Panel shows "No data" | Check the real metric name in the metric browser (units change the suffix) |
| Alert stays Normal | It needs about 2 minutes of incident data; check the query returns a number in Explore |
| Datadog monitors stay OK | Monitors read trailing windows; data must be sent live, not back-filled |
| Test import error | `pip install -r grafana\requirements.txt` |
| `Daily limit reached` | Try again tomorrow |
| `claude` not found | Install Claude Code and log in, or use the paste-into-claude.ai route |

---

## 19. Using this in production

This project is a **lab**, but the pattern is what real teams do. Here is how each part maps to a production setup, and what you must change.

### 19.1 Where this pattern is used

| Lab feature | Real-world use |
|---|---|
| SLO + burn-rate alert | Paging on **customer impact** instead of CPU or single-error noise (Google SRE multi-window, multi-burn-rate alerting) |
| Datadog definitions as JSON | Keeping monitors, dashboards and SLOs in Git, reviewed in pull requests, applied by CI (Terraform or the Datadog API) |
| OpenTelemetry to a backend | A **vendor-neutral** instrumentation layer, so you can switch or dual-ship backends without changing application code |
| Deploy and rollback markers | Correlating "what changed" with "what broke" during incidents, and tracking change failure rate |
| Composite or tuned alert | Cutting alert noise to protect on-call engineers |
| Dual-vendor comparison | Migration or vendor evaluation (Datadog to Grafana or the other way) |
| AI triage | A first-draft incident summary for on-call engineers |

### 19.2 What to change for production

| Area | Lab | Production |
|---|---|---|
| Data | Fake story from a script | Real services instrumented with the OpenTelemetry SDK or auto-instrumentation |
| Collection | Script sends directly | **OpenTelemetry Collector** (agent or gateway) for batching, retries, sampling, scrubbing and routing to one or more backends |
| Notifications | Blackhole webhook | Real contact points: pager (PagerDuty or Opsgenie), chat, with **escalation policies** and on-call schedules |
| Alerting windows | One window for Grafana | **Multi-window, multi-burn-rate** alerts: for example 14.4x over 1h/5m (page) and 6x over 6h/30m (page) plus 1x over 3 days (ticket) |
| SLO targets | 99.5% invented | Chosen with the business, per user journey, reviewed regularly |
| Infrastructure as code | Python plus JSON | **Terraform** (Datadog and Grafana providers) or Grafana as code, run from CI with plan review and state |
| Secrets | Local key files | A **secrets manager** (Vault, cloud KMS), short-lived tokens, rotation, no keys in CI logs |
| Access | One user | SSO, RBAC, audit trails, separate prod and non-prod |
| Data hygiene | Emails masked in a toy generator | Central **PII scrubbing** in the Collector, retention policy, compliance review |
| Cost control | Hard run caps | **Cardinality** limits, log sampling, tiered retention, usage alerts |
| Runbooks | None | Each alert links to a runbook and a dashboard |
| After incidents | AI summary | Blameless **post-incident review** with action items tracked |
| AI triage | Offline, fake bundle | Read-only model over **sanitised** alert, deploy and metric context; never auto-remediates; human approves actions; tested like any other change |

### 19.3 A production rollout, in order

1. Instrument one critical user journey (login, checkout) with OpenTelemetry.
2. Define one SLO for it with the business and agree the error budget policy.
3. Add multi-burn-rate alerts that page a real on-call rotation, each linking a runbook.
4. Put dashboards and monitors in Git and apply them from CI.
5. Add deploy markers from your CD pipeline.
6. Add the Collector with PII scrubbing, sampling and cost limits.
7. Review alerts monthly: delete noisy ones, tune thresholds.
8. Only then add AI-assisted triage, read-only, behind the same data-handling rules.

### 19.4 Which industries need this

Anything with an online service that must stay up: **e-commerce and retail, banking and payments, SaaS products, streaming and media, logistics and delivery apps, healthcare portals, gaming, and telecom**. The roles that use these skills are **SRE, DevOps, platform, observability and cloud operations engineers**.

---

## 20. Honest limits

- The data is **fake** and comes from one simulated service.
- The Datadog half has **no traces** (that would need the Datadog Agent or a preview OTLP endpoint).
- Prometheus, Loki and Tempo are the **hosted** versions inside Grafana Cloud, not self-run.
- Grafana alert rules are created in the UI, not as code.
- The Grafana SLO and error-ratio panels show "No data" while there are zero errors.
- The alert thresholds and the 99.5% SLO are examples, not business-derived.
- `gate` is a checklist, not a security certification.
- AI triage reads a prepared summary, not live telemetry, so it demonstrates the pattern rather than running in a real on-call flow.

---

## 21. What I learned / interview talking points

- "I defined a Datadog setup as code (pipeline, log-based metrics, SLO, monitors, dashboard) and built and removed it with one command."
- "I instrumented a service with OpenTelemetry and sent traces, metrics and logs to Grafana Cloud, then used PromQL, LogQL and TraceQL to go from symptom to cause after a specific release."
- "I ran the same incident through two vendors and compared how each one detects, links the deploy, and alerts, with no alert able to notify a real person."
- "I use SLOs and burn rate to alert on customer impact, and I can explain why 14.4 is a fast-burn threshold."
- "I added an AI triage step with guardrails: no tools, no API key, redacted input, prompt-injection-aware, and graded against a planted cause."
- "I built safety into the tooling: least-privilege keys, endpoint allow-lists, no redirects, volume caps, masked PII, a hash-chained audit log, a kill switch, and a destroy that only touches what it created."
- "CI runs the tests, the safety gate, the leak check and a dry run on every push, with no secrets."

---

## 22. Ideas for next

- Terraform or API-managed Grafana alert rules and dashboards
- Datadog traces through an OTLP route or the Datadog Agent
- Exemplars linking a metric spike to a trace
- A second service with real context propagation
- An OpenTelemetry Collector in front of both backends
- Multi-window, multi-burn-rate alerts on Grafana
- A real small app instead of the fake generator

---

## 23. Licence

MIT. See [`LICENSE`](LICENSE).