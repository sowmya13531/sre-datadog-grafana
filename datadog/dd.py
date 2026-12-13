#!/usr/bin/env python3
"""Observability-as-Code with SLOs and deploy correlation (Datadog). Standard library only. ALL DATA IS FAKE.
Offline: check, generate, plan, gate, leakcheck, lockdown, audit-verify, state, where.  Network: smoke, run, apply, destroy, rebuild, status."""
import argparse
import json
import sys
import uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from ddlab import audit, config as C, iac, safety, shop, ship   # noqa: E402
OUT = C.ROOT / "out"

def out_write(name, text):
    OUT.mkdir(exist_ok=True); (OUT / name).write_text(text, encoding="utf-8")

def cfg_or_die(need):
    try:
        cfg = C.load_config(need)
    except C.ConfigError as err:
        audit.log("config", "denied", why=str(err)[:100]); sys.exit(f"CONFIG PROBLEM: {err}")
    for w in C.env_file_warnings(): print("WARNING:", w)
    return cfg

def need_yes(args, what):
    if not args.yes: sys.exit(f"This will {what}. Add --yes to go ahead (or use `plan` to preview).")

def cmd_check(args):
    vals, keys = C.load_env_file(C.ENV_FILE), ("DD_SITE", "DD_API_KEY", "DD_APP_KEY")
    print(f"Key file: {C.ENV_FILE}  ({'found' if C.ENV_FILE.exists() else 'not found'})")
    for k in keys: print(f"  {k:12}", "set" if vals.get(k) else "MISSING", ("-> " + (vals[k] if k == "DD_SITE" else C.mask(vals[k]))) if vals.get(k) else "")
    print("Lockdown:", "ON" if safety.lockdown_active() else "off"); problems = iac.validate(iac.load_defs())
    print("Definitions:", "all valid and lab-marked" if not problems else "\n  " + "\n  ".join(problems))
    try:
        C.load_config(()); print("Config OK (no network used).")
    except C.ConfigError as err: print("CONFIG PROBLEM:", err)

def cmd_generate(args):
    run_id = args.run_id or uuid.uuid4().hex[:8]
    if not safety.valid_run_id(run_id): sys.exit("run id: letters, digits, - and _ only.")
    live = getattr(args, "live", False); end = shop.datetime.now(shop.timezone.utc) + shop.timedelta(minutes=args.minutes) if live else None   # live: the story starts NOW
    records, markers, stats = shop.build_run(run_id, args.lines, args.minutes, args.seed, end=end)
    out_write(f"{run_id}.jsonl", "\n".join(json.dumps(r) for r in records)); out_write(f"{run_id}.expected.json", json.dumps(stats, indent=2))
    print(f"Run id {run_id}: {len(records)} fake lines + {len(markers)} deploy markers written to out/ (nothing sent).")
    for name, p in stats["phases"].items(): print(f"  {name:9} release {p['release']}  checkout success {p['checkout_availability_pct']:6.2f}%  payment p95 {p['payment_p95_ms']} ms  errors {p['errors']}")
    return run_id, records, markers

def cmd_smoke(args):
    cfg, now = cfg_or_die(("api",)), shop.iso(shop.datetime.now(shop.timezone.utc)); safety.check_run_allowed(3)
    recs = [{"timestamp": now, "message": f"smoke test line {i} (fake)", "status": "info", "service": "checkout", "ddsource": "incident-lab", "hostname": "fake-shop-01", "ddtags": "env:lab,lab:true,run_id:smoke"} for i in range(3)]
    ok, sent, msg = ship.send_logs(cfg, recs, pause=0); audit.log("smoke", "ok" if ok else "error", sent=sent); print("Smoke test:", f"sent {sent} lines. Find them in Datadog > Logs: source:incident-lab run_id:smoke" if ok else msg)
    if ok: safety.record_run()

def _progress():
    last = [-1]
    def show(n, total):
        if n // max(total // 5, 1) != last[0]: last[0] = n // max(total // 5, 1); print(f"  {n}/{total} lines sent", flush=True)
    return show

def cmd_run(args):
    args.live = not args.backfill; run_id, records, markers = cmd_generate(args)
    need_yes(args, f"send {len(records)} fake log lines and {len(markers)} markers to Datadog" + (f" in real time over {args.minutes} minutes" if args.live else " (backfilled: monitors will NOT fire)"))
    try:
        safety.check_run_allowed(len(records))
    except ValueError as err: audit.log("run", "denied", why=str(err)); sys.exit(str(err))
    cfg = cfg_or_die(("api",))
    try:
        ok, sent, msg = ship.send_live(cfg, records, markers, progress=_progress(), warn=lambda m: print("\nWARNING: " + m, flush=True)) if args.live else (*ship.send_logs(cfg, records), )
    except KeyboardInterrupt: audit.log("run", "error", run_id=run_id); sys.exit("Stopped by you. Partial data may be in Datadog.")
    if not ok: audit.log("run", "error", run_id=run_id, sent=sent); sys.exit(f"Stopped after {sent} lines. {msg}")
    ok2, msg2 = (True, "sent live") if args.live else ship.send_events(cfg, markers); audit.log("run", "ok" if ok2 else "error", run_id=run_id, sent=sent); safety.record_run()
    print(f"Sent {sent} lines. Markers: {'sent' if ok2 else msg2}.\nOpen Datadog > Logs (source:incident-lab run_id:{run_id}) and the [lab] dashboard.")

def cmd_plan(args): print("\n".join(iac.plan(iac.load_defs()))); print("(preview only: nothing was sent)")

def _defs_or_die():
    defs = iac.load_defs(); problems = iac.validate(defs)
    if problems: sys.exit("Definitions rejected:\n  " + "\n  ".join(problems))
    return defs

def _show(ok, lines): print("\n".join(lines)); return ok

def cmd_apply(args):
    defs = _defs_or_die(); need_yes(args, f"create up to {len(defs)} [lab] objects in Datadog"); ok = _show(*iac.apply(cfg_or_die(("api", "app")), defs))
    print("Done. Open the [lab] dashboard and Monitors page." if ok else "Stopped. Fix the problem, then run apply again (existing objects are skipped) or destroy.")

def cmd_destroy(args):
    need_yes(args, "delete every object recorded in .dd_state.json (only if it still has the [lab] marker)"); ok = _show(*iac.destroy(cfg_or_die(("api", "app"))))
    print("Everything recorded is gone." if ok else "Some items were not deleted (see above).")

def cmd_rebuild(args): cmd_destroy(args); cmd_apply(args)

def cmd_status(args): print("\n".join(iac.status(cfg_or_die(("api", "app"))) or ["Nothing recorded (apply has not run)."]))

def cmd_leakcheck(args):
    found = safety.leak_scan()
    for f, n, kind in found: print(f"  {f}:{n}  {kind}")
    print("Leak check passed: no keys or real-looking emails found." if not found else f"{len(found)} possible leak(s): fix before you share the project.")
    if found: sys.exit(1)

def cmd_gate(args):
    problems = iac.validate(iac.load_defs()); src = (C.ROOT / "src" / "ddlab" / "httpc.py").read_text(encoding="utf-8"); ok_audit, msg = audit.verify()
    items = [(not C.synced_folder_problem(C.ENV_FILE) if C.ENV_FILE.exists() else True, "Key file is outside synced folders", "no key file yet" if not C.ENV_FILE.exists() else str(C.ENV_FILE)),
             (not safety.leak_scan(), "No keys / real emails in project files", "run leakcheck for details"), (ok_audit, "Audit log chain intact", msg),
             (not problems, "Definitions valid: lab-marked, no @handles, refs in order", "; ".join(problems) or f"{len(iac.load_defs())} files"),
             ("_NoRedirect" in src and "allowed_hosts" in src, "Egress limited to your Datadog site; redirects not followed", "enforced in src/ddlab/httpc.py"),
             (safety.MAX_LINES_PER_RUN <= 3000 and safety.MAX_SENDS_TOTAL <= 20, "Hard send limits configured", f"{safety.MAX_LINES_PER_RUN} lines/run"),
             (True, "Lockdown switch available", "currently " + ("ON" if safety.lockdown_active() else "off"))]
    for ok, label, detail in items: print(("MET " if ok else "GAP "), label, " - ", detail)
    print("Gate passed. This is a checklist, not a certification." if all(i[0] for i in items) else "Gate NOT passed: fix the GAP lines."); sys.exit(0 if all(i[0] for i in items) else 1)

def cmd_lockdown(args):
    if args.mode == "status": print("Lockdown is", "ON" if safety.lockdown_active() else "off"); return
    safety.set_lockdown(args.mode == "on"); audit.log("lockdown", "ok", mode=args.mode); print("Lockdown", args.mode)

def cmd_audit_verify(args): ok, msg = audit.verify(); print(msg); sys.exit(0 if ok else 1)

def cmd_state(args): print(json.dumps({"sends": safety._load_state(safety.STATE_FILE), "recorded_objects": iac._state()["resources"]}, indent=2))

def cmd_where(args):
    print(f"Key file in use: {C.ENV_FILE}  ({'exists' if C.ENV_FILE.exists() else 'missing'})")
    for k, v in C.load_env_file(C.ENV_FILE).items(): print(f"  {k}: {v if k == 'DD_SITE' else C.mask(v)}")

A = lambda *a, **k: (a, k)
GEN, YES = [A("--lines", type=int, default=1600), A("--minutes", type=int, default=16), A("--seed", type=int, default=42), A("--run-id")], [A("--yes", action="store_true")]
COMMANDS = [("check", cmd_check, []), ("generate", cmd_generate, GEN), ("smoke", cmd_smoke, []), ("run", cmd_run, GEN + YES + [A("--backfill", action="store_true", help="send everything at once (no alerts will fire)")]), ("plan", cmd_plan, []), ("apply", cmd_apply, YES),
            ("destroy", cmd_destroy, YES), ("rebuild", cmd_rebuild, YES), ("status", cmd_status, []), ("leakcheck", cmd_leakcheck, []), ("gate", cmd_gate, []),
            ("lockdown", cmd_lockdown, [A("mode", choices=("on", "off", "status"))]), ("audit-verify", cmd_audit_verify, []), ("state", cmd_state, []), ("where", cmd_where, [])]

def main():
    p = argparse.ArgumentParser(description="Observability-as-Code with SLOs and Deploy Correlation (Datadog)"); sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, arguments in COMMANDS:
        sp = sub.add_parser(name); [sp.add_argument(*a, **k) for a, k in arguments]; sp.set_defaults(fn=fn)
    args = p.parse_args(); args.fn(args)

if __name__ == "__main__": main()