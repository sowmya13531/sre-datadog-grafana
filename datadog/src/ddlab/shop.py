"""Fake online shop (catalog / checkout / payment). Deterministic per seed: normal (25%, v2.3.0) -> incident (50%, v2.3.1: slow payment +
checkout errors) -> recovery (25%, rolled back to v2.3.0). ALL DATA IS FAKE (customer-0042, @example.invalid)."""
import random
from datetime import datetime, timedelta, timezone
SERVICES, SERVICE_WEIGHTS = ("catalog", "checkout", "payment"), (40, 35, 25)
PHASES = (("normal", 0.25, "v2.3.0"), ("incident", 0.50, "v2.3.1"), ("recovery", 0.25, "v2.3.0")); SLO_TARGET = 99.5
PROFILE = {"catalog": {"normal": (60, 15, 0.001), "incident": (70, 20, 0.002), "recovery": (65, 15, 0.001)},
           "checkout": {"normal": (250, 60, 0.003), "incident": (2600, 700, 0.30), "recovery": (350, 100, 0.012)},
           "payment": {"normal": (180, 40, 0.002), "incident": (2400, 600, 0.35), "recovery": (300, 80, 0.012)}}
ROUTES = {"catalog": "GET /products", "checkout": "POST /checkout", "payment": "POST /payments/authorize"}
SLOW_MS = {"catalog": 500, "checkout": 1500, "payment": 1000}
ERROR_REASONS = (("payment_gateway_timeout", 504, 0.6), ("db_connection_pool_exhausted", 500, 0.4))

def iso(ts): return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{ts.microsecond // 1000:03d}Z"

def _percentile(values, pct):
    if not values: return 0.0
    ordered = sorted(values)
    return float(ordered[max(0, min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1))))])

def phase_bounds(total_seconds):
    bounds, cursor = [], 0.0
    for name, share, release in PHASES:
        bounds.append((name, release, cursor, cursor + total_seconds * share)); cursor += total_seconds * share
    return bounds

def marker_event(run_id, kind, version, when, text):
    """A deploy/rollback marker, shaped for Datadog's Events API."""
    return {"title": f"{kind.capitalize()} {version} (fake shop)", "text": text, "alert_type": "info", "date_happened": int(when.timestamp()),
            "tags": ["lab:true", "env:lab", f"event:{kind}", f"version:{version}", f"run_id:{run_id}"], "kind": kind, "version": version, "at": iso(when)}

def build_run(run_id, lines=2000, minutes=20, seed=42, end=None):
    """Return (records, markers, stats). Timestamps end at `end` (default: now, UTC)."""
    if lines < 20: raise ValueError("lines must be at least 20")
    rng, end = random.Random(seed), end or datetime.now(timezone.utc); total_seconds = minutes * 60
    start, bounds, order_no, records = end - timedelta(seconds=total_seconds), phase_bounds(total_seconds), 1000, []
    per = {name: {"requests": 0, "checkout": 0, "failed": 0, "errors": 0, "payment_ms": [], "reasons": {}} for name, *_ in bounds}
    for name, release, a, b in bounds:
        ph = per[name]
        for offset in sorted(rng.uniform(a, b - 0.001) for _ in range(int(lines * (b - a) / total_seconds))):
            svc = rng.choices(SERVICES, weights=SERVICE_WEIGHTS)[0]; mean, sd, p_err = PROFILE[svc][name]
            dur = max(5, int(rng.gauss(mean, sd))); failed = rng.random() < p_err; status, reason = 200, "none"
            if failed: reason, status, _ = rng.choices(ERROR_REASONS, weights=[w for *_, w in ERROR_REASONS])[0]
            level = "error" if status >= 500 else ("warn" if dur > SLOW_MS[svc] else "info"); order_no += 1; customer = rng.randint(1, 300)
            email = f"user{customer:04d}@example.invalid" if rng.random() < 0.05 else "none"       # fake PII on purpose: masked before sending
            message = f'service={svc} route="{ROUTES[svc]}" status={status} duration_ms={dur} order=ORD-{order_no:05d} reason={reason} email={email} msg="{ROUTES[svc]} -> {status} in {dur} ms"'
            records.append({"timestamp": iso(start + timedelta(seconds=offset)), "message": message, "status": level, "service": svc, "ddsource": "incident-lab",
                            "hostname": "fake-shop-01", "ddtags": f"env:lab,lab:true,run_id:{run_id},release:{release},phase:{name}"}); ph["requests"] += 1
            if level == "error":
                ph["errors"] += 1; ph["reasons"][reason] = ph["reasons"].get(reason, 0) + 1
            if svc == "checkout":
                ph["checkout"] += 1; ph["failed"] += int(failed)
            if svc == "payment": ph["payment_ms"].append(dur)
    markers = [marker_event(run_id, "deploy", "v2.3.1", start + timedelta(seconds=bounds[1][2]), "Deployed v2.3.1 of the fake shop"),
               marker_event(run_id, "rollback", "v2.3.0", start + timedelta(seconds=bounds[2][2]), "Rolled back to v2.3.0 of the fake shop")]
    stats = {"run_id": run_id, "lines": len(records), "slo_target": SLO_TARGET, "phases": {}, "markers": [{k: m[k] for k in ("kind", "version", "at")} for m in markers]}
    for name, release, a, b in bounds:
        ph = per[name]; avail = 100.0 if ph["checkout"] == 0 else 100.0 * (ph["checkout"] - ph["failed"]) / ph["checkout"]
        stats["phases"][name] = {"release": release, "requests": ph["requests"], "errors": ph["errors"], "checkout_requests": ph["checkout"], "checkout_failed": ph["failed"],
                                 "checkout_availability_pct": round(avail, 2), "payment_p95_ms": round(_percentile(ph["payment_ms"], 95)),
                                 "top_reasons": dict(sorted(ph["reasons"].items(), key=lambda kv: -kv[1])), "starts": iso(start + timedelta(seconds=a)), "ends": iso(start + timedelta(seconds=b))}
    return records, markers, stats
