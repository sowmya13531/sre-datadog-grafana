"""Offline tests: a fake OTLP receiver on 127.0.0.1 stands in for Grafana Cloud. Nothing leaves your machine."""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from otlab import audit, config, runner, safety, shop, telemetry   # noqa: E402

class Receiver(BaseHTTPRequestHandler):
    calls, redirect_to = [], None
    def log_message(self, *a): pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)); Receiver.calls.append((self.path, dict(self.headers), body))
        if self.path.startswith("/redir") and Receiver.redirect_to:
            self.send_response(302); self.send_header("Location", Receiver.redirect_to + self.path); self.send_header("Content-Length", "0"); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", "application/x-protobuf"); self.send_header("Content-Length", "0"); self.end_headers()

def serve():
    srv = HTTPServer(("127.0.0.1", 0), Receiver); threading.Thread(target=srv.serve_forever, daemon=True).start(); return srv, f"http://127.0.0.1:{srv.server_port}"

class WithReceiver(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.srv, cls.base = serve()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.srv.server_close()
    def setUp(self): Receiver.calls, Receiver.redirect_to = [], None; self.cfg = config.load_config(env_path=Path("/none"), environ={"OTLAB_TEST_BASE": self.base})

    def send(self, minutes=0.5, rate=4, cfg=None, seed=42):
        tel = telemetry.Telemetry(cfg or self.cfg, metric_interval_ms=600000)
        try:
            summary, total = runner.run_story(tel, minutes, rate, seed, "t1", sleep=lambda s: None); tel.flush()
        finally: tel.shutdown()
        return summary, total

class TestSending(WithReceiver):
    def test_all_three_signals_arrive_with_auth(self):
        _, total = self.send(); paths = {c[0] for c in Receiver.calls}; self.assertEqual(total, 120)
        self.assertTrue({"/v1/traces", "/v1/metrics", "/v1/logs"} <= paths)
        for _, headers, body in Receiver.calls:
            self.assertTrue({k.lower(): v for k, v in headers.items()}.get("authorization", "").startswith("Basic ")); self.assertGreater(len(body), 0)
    def test_emails_never_leave_the_machine_and_fake_data_only(self):
        self.send(minutes=3, rate=5); blob = b"".join(c[2] for c in Receiver.calls)
        self.assertNotIn(b"example.invalid", blob); self.assertNotIn(b"@example", blob); self.assertIn(b"[email-masked]", blob)
        self.assertIn(b"fake-shop", blob); self.assertIn(b"RELEASE MARKER", blob); self.assertIn(b"shop.requests", blob)
    def test_redirects_are_not_followed(self):
        other, other_base = serve(); Receiver.redirect_to = other_base; hits = []
        class Count(BaseHTTPRequestHandler):
            def do_POST(s): hits.append(1); s.send_response(200); s.send_header("Content-Length", "0"); s.end_headers()
            do_GET = do_POST
            def log_message(s, *a): pass
        other.RequestHandlerClass = Count
        try: self.send(cfg=config.Config(self.base + "/redir", "123456", "glc_" + "t" * 24, True))
        finally: other.shutdown(); other.server_close()
        self.assertEqual(hits, []); self.assertTrue(any(c[0].startswith("/redir") for c in Receiver.calls))
    def test_unreachable_receiver_does_not_crash_the_run(self):
        import logging, time
        logging.disable(logging.CRITICAL); t0 = time.time()
        try: summary, total = self.send(minutes=0.1, rate=3, cfg=config.Config("http://127.0.0.1:9", "123456", "glc_" + "t" * 24, True))
        finally: logging.disable(logging.NOTSET)
        self.assertEqual(total, 18); self.assertLess(time.time() - t0, 120)

class TestDryRun(unittest.TestCase):
    def test_dry_run_sends_nothing(self):
        Receiver.calls = []; tel = telemetry.Telemetry(None); summary, total = runner.run_story(tel, 1, 3, 42, "d", sleep=lambda s: None); tel.shutdown()
        self.assertEqual(total, 180); self.assertEqual(Receiver.calls, []); self.assertEqual(sum(p["requests"] for p in summary["phases"].values()), 180)

class TestShop(unittest.TestCase):
    def test_deterministic_and_incident_shape(self):
        a, b = (runner.run_story(telemetry.Telemetry(None), 8, 4, 7, "x", sleep=lambda s: None)[0] for _ in range(2)); self.assertEqual(a, b); p = a["phases"]
        self.assertGreater(p["normal"]["checkout_success_pct"], 99); self.assertLess(p["incident"]["checkout_success_pct"], 99.5)
        self.assertGreater(p["incident"]["payment_p95_ms"], 5 * p["normal"]["payment_p95_ms"]); self.assertEqual(p["incident"]["release"], "v2.3.1"); self.assertEqual(p["recovery"]["release"], "v2.3.0")
    def test_phase_split_is_25_50_25(self):
        names = [shop.phase_at(i, 100)[0] for i in range(100)]; self.assertEqual((names.count("normal"), names.count("incident"), names.count("recovery")), (25, 50, 25))
    def test_fake_email_present_only_as_example_invalid(self):
        import random; rng = random.Random(1); emails = [r["email"] for r in (shop.make_request(rng, "normal", i) for i in range(2000)) if r["email"]]
        self.assertTrue(emails); self.assertTrue(all(e.endswith("@example.invalid") for e in emails))

class TestConfig(unittest.TestCase):
    ENV = {"GC_OTLP_ENDPOINT": "https://otlp-gateway-prod-us-east-0.grafana.net/otlp", "GC_INSTANCE_ID": "123456", "GC_TOKEN": "glc_" + "x" * 30}
    def load(self, **kw): return config.load_config(env_path=Path("/nonexistent"), environ={**self.ENV, **kw})
    def test_good_config_and_header(self):
        c = self.load(); self.assertEqual(c.endpoint, self.ENV["GC_OTLP_ENDPOINT"]); import base64
        self.assertEqual(base64.b64decode(c.auth_header.split()[1]).decode(), "123456:" + "glc_" + "x" * 30)
    def test_bad_values_are_refused(self):
        for bad in ({"GC_OTLP_ENDPOINT": "https://evil.example/otlp"}, {"GC_OTLP_ENDPOINT": "http://otlp-gateway-prod-us-east-0.grafana.net/otlp"}, {"GC_OTLP_ENDPOINT": "https://otlp-gateway-prod-x.grafana.net.evil.example/otlp"},
                    {"GC_OTLP_ENDPOINT": "https://user:pw@otlp-gateway-prod-x.grafana.net/otlp"}, {"GC_INSTANCE_ID": "abc"}, {"GC_TOKEN": "short"}, {"GC_TOKEN": ""}):
            with self.assertRaises(config.ConfigError): self.load(**bad)
    def test_test_base_only_local(self):
        with self.assertRaises(config.ConfigError): config.load_config(env_path=Path("/x"), environ={"OTLAB_TEST_BASE": "http://evil.example"})
    def test_synced_folder_refused(self): self.assertTrue(config.synced_folder_problem("/home/u/OneDrive/x.env")); self.assertIsNone(config.synced_folder_problem("/labs-secrets/x.env"))
    def test_token_is_redacted(self):
        c = self.load(); out = safety.redact(f"oops {c.token} and Authorization: Basic {c.auth_header.split()[1]}"); self.assertNotIn(c.token, out); self.assertNotIn(c.auth_header.split()[1], out)
    def test_lockdown_blocks_config(self):
        with mock.patch.object(safety, "lockdown_active", lambda *a, **k: True), self.assertRaises(config.ConfigError): self.load()

class TestSafetyAndAudit(unittest.TestCase):
    def test_limits(self):
        with tempfile.TemporaryDirectory() as d:
            st = Path(d) / "s.json"
            for minutes, rate in ((31, 3), (0, 3), (5, 6), (5, 0)):
                with self.assertRaises(ValueError): safety.check_run_allowed(minutes, rate, st)
            safety.check_run_allowed(16, 3, st)
            for _ in range(safety.MAX_RUNS_PER_DAY): safety.record_run(st)
            with self.assertRaises(ValueError): safety.check_run_allowed(16, 3, st)
    def test_lockdown_switch(self):
        with tempfile.TemporaryDirectory() as d:
            lock = Path(d) / "lock"; self.assertFalse(safety.lockdown_active(lock)); safety.set_lockdown(True, lock); self.assertTrue(safety.lockdown_active(lock)); safety.set_lockdown(False, lock); self.assertFalse(safety.lockdown_active(lock))
    def test_leak_scan(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.txt").write_text("GC_TOKEN=glc_" + "q" * 30 + "\nmail bob" + "@corp" + ".com\nok x@example.invalid\n"); self.assertEqual({k for _, _, k in safety.leak_scan(d)}, {"Grafana Cloud token", "real-looking email"})
    def test_project_itself_is_clean(self): self.assertEqual(safety.leak_scan(), [])
    def test_audit_chain_detects_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.jsonl"
            for i in range(3): audit.log("x", "ok", path=p, n=i, token="never")
            self.assertTrue(audit.verify(p)[0]); self.assertNotIn("never", p.read_text()); lines = p.read_text().splitlines(); p.write_text("\n".join([lines[0], lines[2]]) + "\n"); self.assertFalse(audit.verify(p)[0])

class TestDashboard(unittest.TestCase):
    def setUp(self): self.d = json.loads((ROOT / "dashboards" / "shop-reliability.json").read_text())
    def test_shape_and_inputs(self):
        self.assertEqual({i["name"] for i in self.d["__inputs"]}, {"DS_PROM", "DS_LOKI", "DS_TEMPO"}); self.assertEqual(len(self.d["panels"]), 6); self.assertTrue(self.d["title"].startswith("[lab]"))
    def test_queries_use_the_metric_names_the_code_emits(self):
        text = json.dumps(self.d); self.assertIn("shop_requests_total", text); self.assertIn("shop_request_duration_milliseconds_bucket", text)
        src = (ROOT / "src" / "otlab" / "telemetry.py").read_text(); self.assertIn('"shop.requests"', src); self.assertIn('"shop.request.duration"', src)
    def test_slo_threshold_and_marker_annotation(self):
        steps = self.d["panels"][0]["fieldConfig"]["defaults"]["thresholds"]["steps"]; self.assertEqual(steps[1]["value"], 0.995); self.assertIn("RELEASE MARKER", json.dumps(self.d["annotations"]))
        marker = (ROOT / "src" / "otlab" / "runner.py").read_text(); self.assertIn("RELEASE MARKER", marker)
    def test_burn_rate_math(self): self.assertAlmostEqual(14.4 * (1 - shop.SLO_TARGET / 100), 0.072)

if __name__ == "__main__":
    unittest.main()
