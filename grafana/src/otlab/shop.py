"""Fake online shop (catalog / checkout / payment). Deterministic per seed: normal (25% of the run, v2.3.0) -> incident (50%, v2.3.1: slow
payment + checkout errors) -> recovery (25%, rolled back to v2.3.0). ALL DATA IS FAKE (customer-0042, @example.invalid)."""
import random
SERVICES, SERVICE_WEIGHTS = ("catalog", "checkout", "payment"), (40, 35, 25)
PHASES = (("normal", 0.25, "v2.3.0"), ("incident", 0.50, "v2.3.1"), ("recovery", 0.25, "v2.3.0")); SLO_TARGET = 99.5
PROFILE = {"catalog": {"normal": (60, 15, 0.001), "incident": (70, 20, 0.002), "recovery": (65, 15, 0.001)},
           "checkout": {"normal": (250, 60, 0.003), "incident": (2600, 700, 0.30), "recovery": (350, 100, 0.012)},
           "payment": {"normal": (180, 40, 0.002), "incident": (2400, 600, 0.35), "recovery": (300, 80, 0.012)}}
ROUTES = {"catalog": "GET /products", "checkout": "POST /checkout", "payment": "POST /payments/authorize"}
SLOW_MS = {"catalog": 500, "checkout": 1500, "payment": 1000}
ERROR_REASONS = (("payment gateway timeout", 504, 0.6), ("db connection pool exhausted", 500, 0.4))

def phase_at(index, total):
    """(name, release) for request number `index` of `total`."""
    share = index / max(total, 1); cursor = 0.0
    for name, portion, release in PHASES:
        cursor += portion
        if share < cursor: return name, release
    return PHASES[-1][0], PHASES[-1][2]

def make_request(rng, phase, order_no):
    """One fake request as a plain dict."""
    svc = rng.choices(SERVICES, weights=SERVICE_WEIGHTS)[0]; mean, sd, p_err = PROFILE[svc][phase]
    dur = max(5, int(rng.gauss(mean, sd))); failed = rng.random() < p_err; status, reason = 200, None
    if failed: reason, status, _ = rng.choices(ERROR_REASONS, weights=[w for *_, w in ERROR_REASONS])[0]
    level = "error" if status >= 500 else ("warn" if dur > SLOW_MS[svc] else "info"); customer = rng.randint(1, 300)
    email = f"user{customer:04d}@example.invalid" if rng.random() < 0.05 else None        # fake PII on purpose: masked before logging
    return {"service": svc, "route": ROUTES[svc], "dur": dur, "status": status, "reason": reason, "level": level, "failed": failed,
            "order": f"ORD-{order_no:05d}", "customer": f"customer-{customer:04d}", "email": email}

def _percentile(values, pct):
    if not values: return 0.0
    ordered = sorted(values)
    return float(ordered[max(0, min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1))))])

class Stats:
    """Expected numbers per phase, to compare with what Grafana shows."""
    def __init__(self): self.p = {name: {"release": rel, "requests": 0, "errors": 0, "checkout": 0, "failed": 0, "payment_ms": [], "reasons": {}} for name, _, rel in PHASES}
    def add(self, phase, r):
        ph = self.p[phase]; ph["requests"] += 1
        if r["level"] == "error": ph["errors"] += 1; ph["reasons"][r["reason"]] = ph["reasons"].get(r["reason"], 0) + 1
        if r["service"] == "checkout": ph["checkout"] += 1; ph["failed"] += int(r["failed"])
        if r["service"] == "payment": ph["payment_ms"].append(r["dur"])
    def summary(self):
        out = {}
        for name, ph in self.p.items():
            avail = 100.0 if ph["checkout"] == 0 else 100.0 * (ph["checkout"] - ph["failed"]) / ph["checkout"]
            out[name] = {"release": ph["release"], "requests": ph["requests"], "errors": ph["errors"], "checkout_requests": ph["checkout"], "checkout_failed": ph["failed"],
                         "checkout_success_pct": round(avail, 2), "payment_p95_ms": round(_percentile(ph["payment_ms"], 95)), "top_reasons": dict(sorted(ph["reasons"].items(), key=lambda kv: -kv[1]))}
        return {"slo_target": SLO_TARGET, "phases": out}
