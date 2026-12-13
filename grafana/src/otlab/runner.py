"""Runs the fake incident story and emits traces, metrics and logs through Telemetry. Deterministic per seed."""
import random
import time
from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode
from . import shop
from .safety import mask_emails
MS = 1_000_000

def run_story(tel, minutes, rate, seed=42, run_id="run", sleep=time.sleep, now_ns=time.time_ns, progress=None):
    """Emit minutes*60*rate fake requests. Returns (expected_summary, request_count)."""
    rng, stats, total, order_no, last_release = random.Random(seed), shop.Stats(), max(int(minutes * 60 * rate), 3), 1000, None
    for i in range(total):
        phase, release = shop.phase_at(i, total); order_no += 1; r = shop.make_request(rng, phase, order_no); stats.add(phase, r); start = now_ns()
        if release != last_release:                       # release marker: a log line the dashboard turns into a vertical line
            kind = "deploy" if release == "v2.3.1" else "rollback"
            tel.log("info", f"RELEASE MARKER {kind} {release}", {"lab.marker": kind, "shop.release": release, "lab.run_id": run_id}, start); last_release = release
        attrs = {"http.route": r["route"], "http.status_code": r["status"], "shop.release": release, "shop.phase": phase, "order.id": r["order"], "customer.id": r["customer"], "lab.run_id": run_id}
        end = start + r["dur"] * MS; span = tel.tracer.start_span(r["route"], kind=SpanKind.SERVER, start_time=start, attributes=attrs); ctx = trace.set_span_in_context(span)
        if r["service"] == "checkout":                    # children make the trace worth looking at: which step was slow?
            pay_start, pay_end = start + 5 * MS, end - 10 * MS if r["dur"] > 30 else end
            child = tel.tracer.start_span("payment.authorize", context=ctx, kind=SpanKind.CLIENT, start_time=pay_start, attributes={"peer.service": "payment"})
            if r["failed"]: child.set_status(Status(StatusCode.ERROR, r["reason"]))
            child.end(end_time=pay_end); db = tel.tracer.start_span("db.query orders", context=ctx, kind=SpanKind.CLIENT, start_time=start, attributes={"db.system": "postgresql"})
            db.end(end_time=start + min(r["dur"], 40) * MS)
        if r["failed"]: span.set_status(Status(StatusCode.ERROR, r["reason"])); span.set_attribute("error.reason", r["reason"])
        span.end(end_time=end)
        mattrs = {"service": r["service"], "route": r["route"], "status_class": f"{r['status'] // 100}xx", "release": release}; tel.requests.add(1, mattrs); tel.duration.record(r["dur"], mattrs)
        body = mask_emails(f"{r['route']} -> {r['status']} in {r['dur']} ms" + (f" ({r['reason']})" if r["reason"] else "") + f" order={r['order']}" + (f" email={r['email']}" if r["email"] else ""))
        tel.log(r["level"], body, {**attrs, **({"error.reason": r["reason"]} if r["reason"] else {})}, start, span)
        if progress and i % max(total // 10, 1) == 0: progress(i, total, phase)
        sleep(1.0 / rate)
    return stats.summary(), total
