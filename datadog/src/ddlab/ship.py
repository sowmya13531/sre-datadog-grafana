"""Sends fake logs (Logs intake) and deploy markers (Events API v2). Emails are masked BEFORE sending."""
import time
from datetime import datetime, timezone
from .httpc import request, explain
from .safety import mask_emails
CHUNK = 500      # Datadog accepts up to 1000 entries per request

def send_logs(cfg, records, pause=0.3, chunk=CHUNK):
    """Returns (ok, sent_count, message)."""
    sent = 0
    for i in range(0, len(records), chunk):
        body = [{**r, "message": mask_emails(r["message"])} for r in records[i:i + chunk]]
        code, text = request(cfg, "POST", cfg.intake_base + "/api/v2/logs", {"DD-API-KEY": cfg.api_key}, body)
        if code not in (200, 202): return False, sent, f"HTTP {code}: {text[:300]}  -> {explain(code)}"
        sent += len(body); time.sleep(pause)
    return True, sent, "ok"

def event_body(m):
    """Datadog Events API v2 'change' event (the v1 events API is disabled on newer orgs)."""
    prev = "v2.3.0" if m["kind"] == "deploy" else "v2.3.1"
    return {"data": {"type": "event", "attributes": {
        "category": "change", "title": m["title"], "message": m["text"], "tags": m["tags"],
        "timestamp": datetime.fromtimestamp(m["date_happened"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "attributes": {"changed_resource": {"name": "fake-shop", "type": "configuration"},
                       "prev_value": {"release": prev}, "new_value": {"release": m["version"]}}}}}

def send_events(cfg, markers):
    for m in markers:
        headers = {"DD-API-KEY": cfg.api_key, **({"DD-APPLICATION-KEY": cfg.app_key} if cfg.app_key else {})}
        code, text = request(cfg, "POST", cfg.api_base + "/api/v2/events", headers, event_body(m))
        if code not in (200, 201, 202): return False, f"HTTP {code}: {text[:300]}  -> {explain(code)}"
    return True, "ok"

epoch = lambda iso_text: datetime.strptime(iso_text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc).timestamp()

def send_live(cfg, records, markers, now=time.time, sleep=time.sleep, batch_s=10, progress=None, warn=None):
    """Real-time pacing: every record and marker is sent only when its timestamp is due, so monitors (which look at the LAST few minutes)
    can fire during the incident. `records` must be sorted by timestamp. Returns (ok, sent_count, message)."""
    due_at, i, j, sent = [epoch(r["timestamp"]) for r in records], 0, 0, 0
    while i < len(records) or j < len(markers):
        t = now(); k = i
        while k < len(records) and due_at[k] <= t: k += 1
        if k > i:
            ok, n, msg = send_logs(cfg, records[i:k], pause=0)
            if not ok: return False, sent, msg
            sent += n; i = k
        while j < len(markers) and markers[j]["date_happened"] <= t:
            ok, msg = send_events(cfg, [markers[j]])
            if not ok and warn: warn(f"deploy marker skipped (logs keep flowing): {msg}")   # markers are decoration; the logs drive the monitors
            j += 1
        if progress: progress(sent, len(records))
        pending = ([due_at[i]] if i < len(records) else []) + ([markers[j]["date_happened"]] if j < len(markers) else [])
        if pending: sleep(max(0.2, min(batch_s, min(pending) - now())))
    return True, sent, "ok"