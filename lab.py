#!/usr/bin/env python3
"""One front door for both halves of the lab (standard library only). ALL DATA IS FAKE.
  python lab.py test | check | gate | leakcheck | dry-run      -> offline, run for both halves
  python lab.py run --yes                                      -> send the same incident story to Datadog AND Grafana Cloud
  python lab.py datadog <command>   /   python lab.py grafana <command>   -> pass a command to one half (see its --help)"""
import subprocess
import sys
import threading
from pathlib import Path
ROOT = Path(__file__).resolve().parent
HALVES = {"datadog": ("datadog", "dd.py"), "grafana": ("grafana", "otlab.py")}

def call(half, *args):
    folder, script = HALVES[half]; print(f"\n=== {half}: {script} {' '.join(args)} ===", flush=True)
    return subprocess.call([sys.executable, str(ROOT / folder / script), *args], cwd=ROOT / folder)

def both_live(minutes="16"):
    """Both halves send the same story AT THE SAME TIME, so every dashboard and alert sees the incident together (about 16 minutes)."""
    jobs = {"datadog": ["run", "--yes", "--minutes", minutes, "--lines", str(int(100 * float(minutes)))], "grafana": ["run", "--yes", "--minutes", minutes]}; procs = {}
    def pump(name, proc):
        for line in proc.stdout: print(f"[{name:7}] {line.rstrip()}", flush=True)
    for name, args in jobs.items():
        folder, script = HALVES[name]; procs[name] = subprocess.Popen([sys.executable, "-u", str(ROOT / folder / script), *args], cwd=ROOT / folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    threads = [threading.Thread(target=pump, args=(n, p)) for n, p in procs.items()]; [t.start() for t in threads]
    try:
        codes = {n: p.wait() for n, p in procs.items()}
    except KeyboardInterrupt:
        [p.terminate() for p in procs.values()]; print("Stopped by you."); return 130
    [t.join() for t in threads]; print("\nResult:", ", ".join(f"{n} {'OK' if c == 0 else 'FAILED (see above)'}" for n, c in codes.items())); return int(any(codes.values()))

def tests():
    code = 0
    for half, (folder, _) in HALVES.items():
        print(f"\n=== {half}: unit tests ===", flush=True); code |= subprocess.call([sys.executable, "-W", "ignore", "-m", "unittest", "discover", "-s", "tests"], cwd=ROOT / folder)
    if code: print("\nIf the grafana tests fail with ImportError, run: pip install -r grafana/requirements.txt")
    return code

def main(argv):
    if not argv or argv[0] in ("-h", "--help"): print(__doc__); return 0
    cmd, rest = argv[0], argv[1:]
    if cmd in HALVES: return call(cmd, *rest)
    if cmd == "test": return tests()
    if cmd in ("check", "gate", "leakcheck"): return call("datadog", cmd) | call("grafana", cmd)
    if cmd == "dry-run": return call("datadog", "generate") | call("grafana", "dry-run")
    if cmd == "run":
        if "--yes" not in rest: print("This sends fake data to Datadog (about 2,000 log lines) AND to Grafana Cloud (about 16 minutes of traffic). Add --yes to go ahead, or use `dry-run`."); return 1
        if not (ROOT / "datadog" / ".dd_state.json").exists(): print("Datadog objects do not exist yet. Run first: python lab.py datadog apply --yes"); return 1
        return both_live(rest[rest.index("--minutes") + 1] if "--minutes" in rest else "16")
    print(f"Unknown command {cmd!r}.\n{__doc__}"); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
