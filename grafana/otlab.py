#!/usr/bin/env python3
"""Free Observability Lab: OpenTelemetry -> Grafana Cloud Free (Prometheus-compatible metrics, Loki logs, Tempo traces). ALL DATA IS FAKE.
Offline: check, dry-run, gate, leakcheck, lockdown, audit-verify, state, where.  Network: smoke, run."""
import argparse
import json
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from otlab import audit, config as C, safety   # noqa: E402
OUT = C.ROOT / "out"

def out_write(name, text):
    OUT.mkdir(exist_ok=True); (OUT / name).write_text(text, encoding="utf-8")

def cfg_or_die():
    try:
        return C.load_config()
    except C.ConfigError as err:
        audit.log("config", "denied", why=safety.redact(str(err))[:100]); sys.exit(f"CONFIG PROBLEM: {err}")

def table(summary):
    for name, p in summary["phases"].items(): print(f"  {name:9} release {p['release']}  checkout success {p['checkout_success_pct']:6.2f}%  payment p95 {p['payment_p95_ms']} ms  errors {p['errors']}")

def _story(args, cfg, label):
    from otlab import runner, telemetry          # imported here so offline commands work even before `pip install`
    tel = telemetry.Telemetry(cfg); run_id = args.run_id or label + uuid.uuid4().hex[:6]
    if not safety.valid_run_id(run_id): sys.exit("run id: letters, digits, - and _ only.")
    show = (lambda i, n, ph: print(f"  {i}/{n} requests sent (phase: {ph})", flush=True)) if cfg else None
    try:
        summary, total = runner.run_story(tel, args.minutes, args.rate, args.seed, run_id, sleep=(lambda s: None) if cfg is None else __import__("time").sleep, progress=show)
        if cfg: tel.flush()
    finally:
        tel.shutdown()
    out_write(f"{run_id}.expected.json", json.dumps({"run_id": run_id, **summary}, indent=2)); return run_id, summary, total

def cmd_check(args):
    vals, keys = C.load_env_file(C.ENV_FILE), ("GC_OTLP_ENDPOINT", "GC_INSTANCE_ID", "GC_TOKEN")
    print(f"Key file: {C.ENV_FILE}  ({'found' if C.ENV_FILE.exists() else 'not found'})")
    for k in keys: print(f"  {k:17}", "set" if vals.get(k) else "MISSING", ("-> " + (vals[k] if k != "GC_TOKEN" else C.mask(vals[k]))) if vals.get(k) else "")
    print("Lockdown:", "ON" if safety.lockdown_active() else "off")
    try:
        C.load_config(); print("Config OK (no network used).")
    except C.ConfigError as err: print("CONFIG PROBLEM:", err)

def cmd_dry_run(args):
    run_id, summary, total = _story(args, None, "dry"); print(f"Dry run {run_id}: {total} fake requests simulated, NOTHING sent. Expected numbers:"); table(summary)

def cmd_run(args):
    try:
        safety.check_run_allowed(args.minutes, args.rate)
    except ValueError as err: audit.log("run", "denied", why=str(err)); sys.exit(str(err))
    total = int(args.minutes * 60 * args.rate)
    if not args.yes: sys.exit(f"This will send about {total} fake requests (traces, metrics, logs) to your Grafana Cloud Free stack over {args.minutes} minutes. Add --yes to go ahead, or use `dry-run`.")
    cfg = cfg_or_die(); print(f"Sending fake traffic for {args.minutes} minutes. Keep this window open. Phases: normal -> incident -> recovery.")
    try:
        run_id, summary, total = _story(args, cfg, "run")
    except KeyboardInterrupt: audit.log("run", "error", why="interrupted"); sys.exit("Stopped by you. Partial data may be in Grafana.")
    audit.log("run", "ok", run_id=run_id, requests=total); safety.record_run(); print(f"Done: {total} requests sent. Expected numbers (compare with Grafana):"); table(summary)

def cmd_smoke(args):
    args.minutes, args.rate, args.run_id, args.seed = 0.4, 3, None, 42
    try:
        safety.check_run_allowed(args.minutes, args.rate)
    except ValueError as err: sys.exit(str(err))
    cfg = cfg_or_die(); run_id, _, total = _story(args, cfg, "smoke"); audit.log("smoke", "ok", run_id=run_id); safety.record_run()
    print(f"Smoke test sent {total} requests. In Grafana > Explore try: Loki {{service_name=\"fake-shop\"}}   Tempo {{ resource.service.name=\"fake-shop\" }}   Prometheus shop_requests_total")

def cmd_leakcheck(args):
    found = safety.leak_scan()
    for f, n, kind in found: print(f"  {f}:{n}  {kind}")
    print("Leak check passed: no tokens or real-looking emails found." if not found else f"{len(found)} possible leak(s): fix before you share the project.")
    if found: sys.exit(1)

def cmd_gate(args):
    src = (C.ROOT / "src" / "otlab" / "telemetry.py").read_text(encoding="utf-8"); ok_audit, msg = audit.verify()
    items = [(not C.synced_folder_problem(C.ENV_FILE) if C.ENV_FILE.exists() else True, "Key file is outside synced folders", str(C.ENV_FILE) if C.ENV_FILE.exists() else "no key file yet"),
             (not safety.leak_scan(), "No tokens / real emails in project files", "run leakcheck for details"), (ok_audit, "Audit log chain intact", msg),
             ("NoRedirectSession" in src and "cfg.endpoint" in src, "Exporters use only the validated Grafana endpoint; redirects not followed", "enforced in src/otlab/telemetry.py"),
             (bool(C.ENDPOINT_RE.pattern) and "grafana" in C.ENDPOINT_RE.pattern, "Endpoint must be your Grafana Cloud OTLP gateway (https)", C.ENDPOINT_RE.pattern),
             (safety.MAX_MINUTES <= 30 and safety.MAX_RATE <= 5 and safety.MAX_RUNS_TOTAL <= 15, "Hard volume limits configured", f"{safety.MAX_MINUTES} min, {safety.MAX_RATE}/s, {safety.MAX_RUNS_TOTAL} runs"),
             (True, "Lockdown switch available", "currently " + ("ON" if safety.lockdown_active() else "off"))]
    for ok, label, detail in items: print(("MET " if ok else "GAP "), label, " - ", detail)
    print("Gate passed. This is a checklist, not a certification." if all(i[0] for i in items) else "Gate NOT passed: fix the GAP lines."); sys.exit(0 if all(i[0] for i in items) else 1)

def cmd_lockdown(args):
    if args.mode == "status": print("Lockdown is", "ON" if safety.lockdown_active() else "off"); return
    safety.set_lockdown(args.mode == "on"); audit.log("lockdown", "ok", mode=args.mode); print("Lockdown", args.mode)

def cmd_audit_verify(args): ok, msg = audit.verify(); print(msg); sys.exit(0 if ok else 1)

def cmd_state(args): print(json.dumps(safety._load_state(safety.STATE_FILE), indent=2))

def cmd_where(args):
    print(f"Key file in use: {C.ENV_FILE}  ({'exists' if C.ENV_FILE.exists() else 'missing'})")
    for k, v in C.load_env_file(C.ENV_FILE).items(): print(f"  {k}: {C.mask(v) if k == 'GC_TOKEN' else v}")

A = lambda *a, **k: (a, k)
GEN = [A("--minutes", type=float, default=16), A("--rate", type=float, default=3, help="requests per second"), A("--seed", type=int, default=42), A("--run-id")]
COMMANDS = [("check", cmd_check, []), ("dry-run", cmd_dry_run, GEN), ("smoke", cmd_smoke, []), ("run", cmd_run, GEN + [A("--yes", action="store_true")]), ("leakcheck", cmd_leakcheck, []),
            ("gate", cmd_gate, []), ("lockdown", cmd_lockdown, [A("mode", choices=("on", "off", "status"))]), ("audit-verify", cmd_audit_verify, []), ("state", cmd_state, []), ("where", cmd_where, [])]

def main():
    p = argparse.ArgumentParser(description="Free Observability Lab (OpenTelemetry -> Grafana Cloud Free)"); sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, arguments in COMMANDS:
        sp = sub.add_parser(name); [sp.add_argument(*a, **k) for a, k in arguments]; sp.set_defaults(fn=fn)
    args = p.parse_args(); args.fn(args)

if __name__ == "__main__": main()
