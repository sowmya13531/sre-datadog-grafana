"""Tiny HTTP helper (standard library only).
Security: HTTPS only to api.<site> / http-intake.logs.<site> of YOUR site (127.0.0.1 only in tests); redirects are NEVER followed
(they would carry your key elsewhere); size cap, timeouts, keys redacted in every error text."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from .safety import redact
MAX_RESPONSE_BYTES = 5 * 1024 * 1024

class EgressBlocked(Exception):
    pass

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None

_OPENER = urllib.request.build_opener(_NoRedirect)

def check_egress(url, cfg):
    p = urllib.parse.urlparse(url)
    if cfg.test_mode and p.scheme == "http" and p.hostname == "127.0.0.1": return
    if p.scheme != "https" or (p.hostname or "") not in cfg.allowed_hosts: raise EgressBlocked(f"Blocked: {p.hostname or url} is not an allowed Datadog host (https only).")
    if p.username or p.password or "@" in p.netloc: raise EgressBlocked("Blocked: credentials inside a URL are not allowed.")

def request(cfg, method, url, headers=None, body=None, timeout=30, retries=3):
    """Returns (status_code, text). status 0 = network problem or blocked."""
    try:
        check_egress(url, cfg)
    except EgressBlocked as err:
        return 0, str(err)
    data = None if body is None else json.dumps(body).encode("utf-8"); hdrs = {"Accept": "application/json", **(headers or {})}
    if data is not None: hdrs["Content-Type"] = "application/json"
    for attempt in range(1, retries + 1):
        try:
            with _OPENER.open(urllib.request.Request(url, data=data, method=method, headers=hdrs), timeout=timeout) as resp: return resp.status, resp.read(MAX_RESPONSE_BYTES).decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            if 300 <= err.code < 400: return err.code, "Blocked: the server tried to redirect; redirects are not followed."
            text = redact(err.read(MAX_RESPONSE_BYTES).decode("utf-8", "replace"))
            if err.code in (429, 503) and attempt < retries:
                time.sleep(min(2 ** attempt, 8))
                continue
            return err.code, text
        except urllib.error.URLError as err:
            return 0, redact(f"Could not reach the address: {err.reason}")
    return 0, "Gave up after retries."

EXPLAIN = {0: "Network problem or blocked address. Check DD_SITE and your internet/proxy.", 400: "Datadog did not accept the data or definition.",
           401: "API key or application key is wrong, deleted, or belongs to another site (check DD_SITE).",
           403: "The key lacks a permission or scope. Add the one named in the message above (application keys can be scoped).",
           404: "Not found (wrong site, or already deleted).", 409: "A resource with this name already exists. It was NOT touched.", 429: "Datadog is busy. Wait a minute and retry."}
explain = lambda code: EXPLAIN.get(code, "Unexpected answer. Read the text above.")
