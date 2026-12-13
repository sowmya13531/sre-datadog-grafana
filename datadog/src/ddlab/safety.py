"""Safety helpers: redaction, run limits, leak check, lockdown (kill switch), validation."""
import json
import re
from datetime import date
from pathlib import Path
from .config import ROOT
STATE_FILE = ROOT / ".dd_send_state.json"; MAX_LINES_PER_RUN, MAX_SENDS_PER_DAY, MAX_SENDS_TOTAL = 3000, 6, 20
_SECRETS = set(); EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

def register_secrets(*values): _SECRETS.update(v for v in values if v and len(v) >= 8)

def redact(text):
    text = str(text)
    for s in _SECRETS: text = text.replace(s, "[REDACTED]")
    return re.sub(r"(?i)(dd-api-key|dd-application-key)\s*[:=]\s*\S+", r"\1: [REDACTED]", text)

mask_emails = lambda text: EMAIL_RE.sub("[email-masked]", text)

def _load_state(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"total": 0, "days": {}}

def check_run_allowed(lines, path=STATE_FILE):
    if lines > MAX_LINES_PER_RUN: raise ValueError(f"Refusing {lines} lines: the limit is {MAX_LINES_PER_RUN} per run.")
    state = _load_state(path)
    if state["days"].get(date.today().isoformat(), 0) >= MAX_SENDS_PER_DAY: raise ValueError(f"Daily limit reached ({MAX_SENDS_PER_DAY} sends). Come back tomorrow.")
    if state["total"] >= MAX_SENDS_TOTAL: raise ValueError(f"Total limit reached ({MAX_SENDS_TOTAL} sends). The lab is meant to be small.")

def record_run(path=STATE_FILE):
    state, today = _load_state(path), date.today().isoformat(); state["total"] += 1
    state["days"][today] = state["days"].get(today, 0) + 1; Path(path).write_text(json.dumps(state, indent=2), encoding="utf-8")

LEAK_PATTERNS = [(re.compile(r"(?i)(dd[_-]api[_-]key|dd[_-]app(lication)?[_-]key)[\"' :=]+[A-Za-z0-9_]{32,}"), "Datadog key"),
                 (re.compile(r"dd(pat|sat)_[A-Za-z0-9_]{10,}"), "Datadog token"), (re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}"), "Anthropic key"),
                 (re.compile(r"[A-Za-z0-9._-]+@(?!example\.invalid)[A-Za-z0-9-]+\.(com|org|net|io|in)\b"), "real-looking email")]
SKIP_DIRS = {"out", "__pycache__", ".venv", "venv", "audit"}; SKIP_FILES = {".env", ".dd_send_state.json", ".dd_state.json"}

def leak_scan(root=ROOT):
    """Return a list of (file, line_number, kind). Fake values in tests and docs are allowed."""
    findings = []
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file() or path.name in SKIP_FILES or any(p in SKIP_DIRS for p in path.relative_to(root).parts) or path.suffix.lower() in {".png", ".jpg", ".zip", ".pyc"}: continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for pattern, kind in LEAK_PATTERNS:
                if pattern.search(line) and not (kind == "Datadog key" and re.search(r"(?i)(example|fake|test|xxxx|your)", line)): findings.append((str(path.relative_to(root)), number, kind))
    return findings

LOCKDOWN_FILE = ROOT / ".lockdown"
lockdown_active = lambda path=LOCKDOWN_FILE: Path(path).exists()

def set_lockdown(on, path=LOCKDOWN_FILE):
    if on: Path(path).write_text("locked\n", encoding="utf-8")
    elif Path(path).exists(): Path(path).unlink()

valid_run_id = lambda run_id: bool(re.match(r"^[A-Za-z0-9_-]{1,40}$", run_id or ""))
