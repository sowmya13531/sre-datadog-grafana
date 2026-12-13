"""Offline tests: a fake Datadog on 127.0.0.1 stands in for the real one. Nothing leaves your machine."""
import json
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ddlab import audit, config, httpc, iac, safety, shop, ship   # noqa: E402

class Fake(BaseHTTPRequestHandler):
    store, calls, fail_on = {}, [], None
    def log_message(self, *a): pass
    def _send(self, code, body=None, headers=None):
        data = json.dumps(body if body is not None else {}).encode(); self.send_response(code)
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def _body(self):
        n = int(self.headers.get("Content-Length") or 0); return json.loads(self.rfile.read(n) or b"null")
    def do_POST(self):
        body = self._body(); Fake.calls.append(("POST", self.path, dict(self.headers), body))
        if self.path == "/redirect": return self._send(302, headers={"Location": "https://evil.example/"})
        if self.path in ("/api/v2/logs", "/api/v2/events"): return self._send(202)
        if Fake.fail_on and Fake.fail_on in self.path: return self._send(403, {"errors": ["missing scope"]})
        kind = self.path.rsplit("/", 1)[-1]; rid = f"id{len(Fake.store) + 1}"
        if self.path == "/api/v2/logs/config/metrics": rid = body["data"]["id"]; obj = body
        elif self.path == "/api/v1/slo": obj = {"data": [{"id": rid, **body}]}
        else: obj = {"id": rid, **body}
        Fake.store[(self.path, rid)] = obj; self._send(200, obj if self.path != "/api/v1/slo" else obj)
    def _find(self):
        for (base, rid), obj in Fake.store.items():
            if self.path == f"{base}/{rid}": return (base, rid), obj
        return None, None
    def do_GET(self):
        Fake.calls.append(("GET", self.path, dict(self.headers), None)); key, obj = self._find()
        if key is None: return self._send(404)
        self._send(200, {"data": obj["data"][0]} if key[0] == "/api/v1/slo" else obj)
    def do_DELETE(self):
        Fake.calls.append(("DELETE", self.path, dict(self.headers), None)); key, _ = self._find()
        if key is None: return self._send(404)
        del Fake.store[key]; self._send(200)

class WithServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Fake); cls.base = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.srv.server_close()
    def setUp(self):
        Fake.store, Fake.calls, Fake.fail_on = {}, [], None; self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "state.json"; p = mock.patch.object(audit, "log", lambda *a, **k: None); p.start(); self.addCleanup(p.stop)
        self.cfg = config.load_config(("api", "app"), env_path=Path(self.tmp.name) / "none", environ={"DD_LAB_TEST_BASE": self.base})
        self.defs = iac.load_defs()

class TestShop(unittest.TestCase):
    def test_deterministic_and_shaped(self):
        a, ma, sa = shop.build_run("r1", end=shop.datetime(2026, 1, 1, tzinfo=shop.timezone.utc)); b, _, _ = shop.build_run("r1", end=shop.datetime(2026, 1, 1, tzinfo=shop.timezone.utc))
        self.assertEqual(a, b); self.assertEqual(len(a), 2000); self.assertEqual([m["kind"] for m in ma], ["deploy", "rollback"])
        p = sa["phases"]; self.assertLess(p["incident"]["checkout_availability_pct"], safety_target := 99.5); self.assertGreater(p["normal"]["checkout_availability_pct"], safety_target - 1)
        self.assertGreater(p["incident"]["payment_p95_ms"], 5 * p["normal"]["payment_p95_ms"]); self.assertEqual(p["incident"]["release"], "v2.3.1")
    def test_record_fields_and_tags(self):
        r = shop.build_run("r2")[0][0]; self.assertEqual(r["ddsource"], "incident-lab"); self.assertIn("lab:true", r["ddtags"]); self.assertIn("run_id:r2", r["ddtags"])
    def test_events_have_lab_tags(self):
        for m in shop.build_run("r3")[1]: self.assertIn("lab:true", m["tags"]); self.assertIsInstance(m["date_happened"], int)
    def test_too_few_lines(self):
        with self.assertRaises(ValueError): shop.build_run("x", lines=5)

class TestGrok(unittest.TestCase):
    def test_pipeline_rule_matches_every_generated_message(self):
        rule = next(d for d in iac.load_defs() if d["kind"] == "pipeline")["spec"]["processors"][0]["grok"]["match_rules"].split(" ", 1)[1]
        kinds = {"notSpace": r"\S+", "integer": r"\d+", "data": r".*"}
        rx = re.compile("^" + "".join(("(" + kinds[m.group(1)] + ")") if (m := re.fullmatch(r"%\{(\w+):[\w.]+\}", part)) else re.escape(part) for part in re.split(r"(%\{\w+:[\w.]+\})", rule)) + "$")
        for r in shop.build_run("g", lines=400)[0]: self.assertRegex(ship.mask_emails(r["message"]), rx)

class TestDefinitions(unittest.TestCase):
    def test_shipped_definitions_are_valid(self): self.assertEqual(iac.validate(iac.load_defs()), [])
    def test_no_monitor_notifies_anyone(self):
        for d in iac.load_defs():
            if d["kind"] == "monitor": self.assertNotIn("@", d["spec"]["message"])
    def test_everything_is_lab_marked_and_tagged(self):
        for d in iac.load_defs():
            self.assertTrue(iac.has_marker(iac.KINDS[d["kind"]][2](d["spec"])))
            if d["kind"] in ("monitor", "slo"): self.assertIn("team:payments", d["spec"]["tags"])
    def test_rejects_handle_missing_marker_missing_tag_and_bad_order(self):
        base = lambda **kw: [{"kind": "monitor", "ref": "m", "file": "x.json", "spec": {"name": "[lab] x", "message": "hi", "tags": ["lab:true"], **kw}}]
        self.assertEqual(iac.validate(base()), []); self.assertTrue(iac.validate(base(message="page @bob")))
        self.assertTrue(iac.validate([{**base()[0], "spec": {"name": "oops", "tags": ["lab:true"]}}])); self.assertTrue(iac.validate(base(tags=[])))
        self.assertTrue(iac.validate(base(query="{{slo.later}}"))); self.assertTrue(iac.validate([{"kind": "nope", "ref": "a", "file": "y.json", "spec": {}}]))
        self.assertTrue(iac.validate(base(options={"notification_preset_name": "show_all"})))
    def test_slo_target_and_composite_wiring(self):
        d = {x["ref"]: x["spec"] for x in iac.load_defs()}; self.assertEqual(d["checkout"]["thresholds"][0]["target"], 99.5)
        self.assertEqual(d["tuned"]["type"], "composite"); self.assertIn("{{monitor.error_rate}}", d["tuned"]["query"]); self.assertIn("burn_rate", d["slo_burn"]["query"])

class TestApplyDestroy(WithServer):
    def test_apply_creates_in_order_with_both_keys(self):
        ok, lines = iac.apply(self.cfg, self.defs, self.state, pause=0); self.assertTrue(ok); posts = [c for c in Fake.calls if c[0] == "POST"]
        self.assertEqual(len(posts), len(self.defs)); self.assertTrue(posts[0][1].endswith("/pipelines")); self.assertTrue(posts[-1][1].endswith("/dashboard"))
        for _, _, headers, _ in posts: self.assertTrue(headers.get("Dd-Api-Key") and headers.get("Dd-Application-Key"))
        self.assertEqual(len(json.loads(self.state.read_text())["resources"]), len(self.defs))
    def test_placeholders_become_real_ids(self):
        iac.apply(self.cfg, self.defs, self.state, pause=0); bodies = [c[3] for c in Fake.calls if c[0] == "POST"]; text = json.dumps(bodies)
        self.assertNotIn("{{", text); tuned = next(b for b in bodies if b.get("type") == "composite"); self.assertRegex(tuned["query"], r"^id\d+ && id\d+$")
    def test_apply_twice_skips_existing(self):
        iac.apply(self.cfg, self.defs, self.state, pause=0); n = len(Fake.calls); ok, lines = iac.apply(self.cfg, self.defs, self.state, pause=0)
        self.assertTrue(ok); self.assertEqual(len(Fake.calls), n); self.assertTrue(all(l.startswith("exists") for l in lines))
    def test_failure_stops_but_state_allows_clean_destroy(self):
        Fake.fail_on = "/api/v1/slo"; ok, lines = iac.apply(self.cfg, self.defs, self.state, pause=0); self.assertFalse(ok); self.assertIn("scope", lines[-1]); Fake.fail_on = None
        ok, _ = iac.destroy(self.cfg, self.state, pause=0); self.assertTrue(ok); self.assertEqual(Fake.store, {})
    def test_destroy_deletes_in_reverse_and_empties_state(self):
        iac.apply(self.cfg, self.defs, self.state, pause=0); Fake.calls.clear(); ok, _ = iac.destroy(self.cfg, self.state, pause=0); self.assertTrue(ok)
        dels = [c[1] for c in Fake.calls if c[0] == "DELETE"]; self.assertTrue(dels[0].startswith("/api/v1/dashboard")); self.assertTrue(dels[-1].startswith("/api/v1/logs/config/pipelines"))
        self.assertEqual(Fake.store, {}); self.assertEqual(json.loads(self.state.read_text())["resources"], [])
    def test_destroy_refuses_object_without_marker(self):
        iac.apply(self.cfg, self.defs, self.state, pause=0)
        for (base, rid), obj in Fake.store.items():
            if base == "/api/v1/monitor" and obj["name"].endswith("(basic)"): obj["name"] = "someone elses monitor"
        ok, lines = iac.destroy(self.cfg, self.state, pause=0); self.assertFalse(ok); self.assertTrue(any(l.startswith("REFUSED") for l in lines)); self.assertEqual(len(Fake.store), 1)
    def test_destroy_only_touches_recorded_ids(self):
        Fake.store[("/api/v1/monitor", "999")] = {"id": "999", "name": "[lab] not recorded"}; iac.apply(self.cfg, self.defs, self.state, pause=0); iac.destroy(self.cfg, self.state, pause=0)
        self.assertIn(("/api/v1/monitor", "999"), Fake.store)
    def test_destroy_with_nothing_recorded_is_a_noop(self):
        ok, lines = iac.destroy(self.cfg, self.state, pause=0); self.assertTrue(ok); self.assertEqual((lines, Fake.calls), ([], []))
    def test_status_shows_monitor_state(self):
        iac.apply(self.cfg, self.defs, self.state, pause=0)
        for (base, _), obj in Fake.store.items():
            if base == "/api/v1/monitor": obj["overall_state"] = "Alert"
        out = iac.status(self.cfg, self.state); self.assertTrue(any("state: Alert" in l for l in out)); self.assertTrue(all(l.startswith("present") for l in out))
    def test_plan_is_offline(self):
        lines = iac.plan(self.defs, self.state); self.assertEqual(len(lines), len(self.defs)); self.assertEqual(Fake.calls, [])

class TestShip(WithServer):
    def test_logs_are_chunked_masked_and_use_api_key_only(self):
        recs = shop.build_run("s", lines=1200)[0]; recs[0]["message"] += " mail bob" + "@corp" + ".com"; ok, sent, _ = ship.send_logs(self.cfg, recs, pause=0, chunk=500)
        calls = [c for c in Fake.calls if c[1] == "/api/v2/logs"]; self.assertTrue(ok); self.assertEqual(sent, len(recs)); self.assertEqual(len(calls), 3); self.assertTrue(all(len(c[3]) <= 500 for c in calls))
        self.assertNotIn("@corp", json.dumps([c[3] for c in calls])); self.assertNotIn("Dd-Application-Key", calls[0][2]); self.assertIn("Dd-Api-Key", calls[0][2])
        self.assertNotIn("@", " ".join(r["message"] for c in calls for r in c[3]))
    def test_events_sent_with_tags(self):
        ok, _ = ship.send_events(self.cfg, shop.build_run("e")[1]); evs = [c[3]["data"]["attributes"] for c in Fake.calls if c[1] == "/api/v2/events"]; self.assertIn("Dd-Application-Key", [c[2] for c in Fake.calls if c[1] == "/api/v2/events"][0]); self.assertTrue(ok); self.assertEqual(len(evs), 2); self.assertIn("lab:true", evs[0]["tags"]); self.assertEqual(evs[0]["category"], "change"); self.assertEqual(evs[0]["attributes"]["new_value"]["release"], "v2.3.1")

class TestLive(unittest.TestCase):
    def test_live_sends_each_record_only_when_due_and_markers_in_time(self):
        end = shop.datetime(2026, 1, 1, 12, 20, tzinfo=shop.timezone.utc); records, markers, _ = shop.build_run("lv", lines=200, minutes=20, end=end); t0 = shop.datetime(2026, 1, 1, 12, 0, tzinfo=shop.timezone.utc).timestamp()
        clock, log = [t0], []
        def fake_logs(cfg, recs, pause=0, chunk=500): log.append(("logs", clock[0], [ship.epoch(r["timestamp"]) for r in recs])); return True, len(recs), "ok"
        def fake_events(cfg, ms): log.append(("event", clock[0], [m["date_happened"] for m in ms])); return True, "ok"
        def fake_sleep(s): clock[0] += s
        with mock.patch.object(ship, "send_logs", fake_logs), mock.patch.object(ship, "send_events", fake_events):
            ok, sent, _ = ship.send_live(None, records, markers, now=lambda: clock[0], sleep=fake_sleep, batch_s=10)
        self.assertTrue(ok); self.assertEqual(sent, len(records)); self.assertEqual(sum(len(x[2]) for x in log if x[0] == "logs"), len(records))
        for kind, at, stamps in log: self.assertTrue(all(st <= at + 1e-6 for st in stamps), (kind, at))       # nothing is ever sent before its timestamp
        self.assertEqual([x[0] for x in log if x[0] == "event"], ["event", "event"]); self.assertGreater(clock[0] - t0, 19 * 60)
    def test_live_marker_failure_does_not_stop_logs(self):
        end = shop.datetime(2026, 1, 1, 12, 20, tzinfo=shop.timezone.utc); records, markers, _ = shop.build_run("lv3", lines=200, minutes=20, end=end); clock = [shop.datetime(2026, 1, 1, 12, 0, tzinfo=shop.timezone.utc).timestamp()]; warns = []
        with mock.patch.object(ship, "send_logs", lambda cfg, recs, pause=0, chunk=500: (True, len(recs), "ok")), mock.patch.object(ship, "send_events", lambda cfg, ms: (False, "HTTP 400: bad")):
            ok, sent, _ = ship.send_live(None, records, markers, now=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s), warn=warns.append)
        self.assertTrue(ok); self.assertEqual(sent, len(records)); self.assertEqual(len(warns), 2); self.assertIn("HTTP 400", warns[0])
    def test_live_stops_on_failure(self):
        records, markers, _ = shop.build_run("lv2", lines=100, minutes=2, end=shop.datetime.now(shop.timezone.utc))
        with mock.patch.object(ship, "send_logs", lambda *a, **k: (False, 0, "HTTP 403")):
            ok, sent, msg = ship.send_live(None, records, markers, now=lambda: shop.datetime.now(shop.timezone.utc).timestamp() + 999, sleep=lambda s: None)
        self.assertFalse(ok); self.assertIn("403", msg)

class TestEgressAndConfig(unittest.TestCase):
    def cfg(self, site="datadoghq.com"): return config.Config(site, "a" * 32, "b" * 40, f"https://api.{site}", f"https://http-intake.logs.{site}")
    def test_only_your_site_over_https(self):
        c = self.cfg(); httpc.check_egress("https://api.datadoghq.com/api/v1/monitor", c); httpc.check_egress("https://http-intake.logs.datadoghq.com/api/v2/logs", c)
        for url in ("https://evil.example/x", "http://api.datadoghq.com/x", "https://api.datadoghq.com.evil.example/x", "https://api.datadoghq.eu/x", "http://127.0.0.1:9/x", "https://user:pw@api.datadoghq.com/x"):
            with self.assertRaises(httpc.EgressBlocked): httpc.check_egress(url, c)
    def test_blocked_request_returns_status_zero(self): self.assertEqual(httpc.request(self.cfg(), "GET", "https://evil.example/")[0], 0)
    def test_site_must_be_known_and_keys_must_differ(self):
        env = lambda **kw: {"DD_SITE": "datadoghq.com", "DD_API_KEY": "a" * 32, "DD_APP_KEY": "b" * 40, **kw}; load = lambda e: config.load_config(("api", "app"), env_path=Path("/nonexistent"), environ=e)
        self.assertEqual(load(env()).api_base, "https://api.datadoghq.com")
        for bad in (env(DD_SITE="evil.example"), env(DD_API_KEY="short"), env(DD_APP_KEY="a" * 32, DD_API_KEY="a" * 32), env(DD_SITE="")):
            with self.assertRaises(config.ConfigError): load(bad)
    def test_test_base_only_local(self):
        with self.assertRaises(config.ConfigError): config.load_config((), env_path=Path("/x"), environ={"DD_LAB_TEST_BASE": "http://evil.example"})
    def test_synced_folder_refused(self):
        self.assertTrue(config.synced_folder_problem("/home/u/OneDrive/dd.env")); self.assertIsNone(config.synced_folder_problem("/labs-secrets/dd.env"))
    def test_keys_are_redacted_everywhere(self):
        safety.register_secrets("k" * 32); self.assertNotIn("k" * 32, safety.redact("oops " + "k" * 32)); self.assertNotIn("abc123", safety.redact("DD-API-KEY: abc123"))

class TestSafetyAndAudit(unittest.TestCase):
    def test_limits_and_lockdown(self):
        with tempfile.TemporaryDirectory() as d:
            st, lock = Path(d) / "s.json", Path(d) / "lock"
            with self.assertRaises(ValueError): safety.check_run_allowed(3001, st)
            for _ in range(safety.MAX_SENDS_PER_DAY): safety.record_run(st)
            with self.assertRaises(ValueError): safety.check_run_allowed(10, st)
            self.assertFalse(safety.lockdown_active(lock)); safety.set_lockdown(True, lock); self.assertTrue(safety.lockdown_active(lock)); safety.set_lockdown(False, lock); self.assertFalse(safety.lockdown_active(lock))
    def test_lockdown_blocks_config(self):
        with mock.patch.object(safety, "lockdown_active", lambda *a, **k: True), self.assertRaises(config.ConfigError): config.load_config(("api",), env_path=Path("/x"), environ={"DD_SITE": "datadoghq.com"})
    def test_leak_scan_finds_keys_and_real_emails(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.txt").write_text("DD_API_KEY=" + "q" * 32 + "\nmail me bob" + "@corp" + ".com\nok x@example.invalid\n"); kinds = {k for _, _, k in safety.leak_scan(d)}
            self.assertEqual(kinds, {"Datadog key", "real-looking email"})
    def test_project_itself_is_clean(self): self.assertEqual(safety.leak_scan(), [])
    def test_audit_chain_detects_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.jsonl"
            for i in range(3): audit.log("x", "ok", path=p, n=i, token="never")
            self.assertTrue(audit.verify(p)[0]); self.assertNotIn("never", p.read_text()); lines = p.read_text().splitlines(); p.write_text("\n".join([lines[0], lines[2]]) + "\n")
            self.assertFalse(audit.verify(p)[0])

class TestRedirect(WithServer):
    def test_redirects_are_not_followed(self):
        code, text = httpc.request(self.cfg, "POST", self.base + "/redirect", {}, {"a": 1}); self.assertEqual(code, 302); self.assertIn("not followed", text)

if __name__ == "__main__":
    unittest.main()