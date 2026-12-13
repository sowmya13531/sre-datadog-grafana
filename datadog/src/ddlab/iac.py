"""Observability-as-Code: definitions/*.json -> Datadog, and back. plan (offline) / apply / destroy / status.
Safety: every definition must carry the lab marker ([lab] / lab.); monitors may not notify anyone (no @handles); destroy deletes ONLY what is
recorded in .dd_state.json AND still carries the marker; nothing is ever updated or deleted by search."""
import json
import re
import time
from pathlib import Path
from . import audit
from .config import ROOT
from .httpc import request, explain
DEF_DIR, STATE_PATH = ROOT / "definitions", ROOT / ".dd_state.json"
KINDS = {"pipeline": ("/api/v1/logs/config/pipelines", lambda r: r["id"], lambda s: s["name"], lambda r: r["name"]),
         "metric": ("/api/v2/logs/config/metrics", lambda r: r["data"]["id"], lambda s: s["data"]["id"], lambda r: r["data"]["id"]),
         "slo": ("/api/v1/slo", lambda r: r["data"][0]["id"], lambda s: s["name"], lambda r: r["data"]["name"]),
         "monitor": ("/api/v1/monitor", lambda r: r["id"], lambda s: s["name"], lambda r: r["name"]),
         "dashboard": ("/api/v1/dashboard", lambda r: r["id"], lambda s: s["title"], lambda r: r["title"])}
MARKERS, REF_RE = ("[lab]", "lab."), re.compile(r"\{\{(\w+)\.(\w+)\}\}")
has_marker = lambda name: str(name).startswith(MARKERS)

def load_defs(path=DEF_DIR):
    return [{**json.loads(f.read_text(encoding="utf-8")), "file": f.name} for f in sorted(Path(path).glob("*.json"))]

def validate(defs):
    """Return a list of problems (empty = safe to plan/apply)."""
    problems, seen = [], set()
    for d in defs:
        kind, ref, spec, where = d.get("kind"), d.get("ref"), d.get("spec"), d["file"]
        if kind not in KINDS or not ref or not isinstance(spec, dict):
            problems.append(f"{where}: needs kind (one of {', '.join(KINDS)}), ref and spec"); continue
        if (kind, ref) in seen: problems.append(f"{where}: duplicate {kind}.{ref}")
        if not has_marker(KINDS[kind][2](spec)): problems.append(f"{where}: name must start with [lab] (metrics: lab.)")
        if kind in ("monitor", "slo") and "lab:true" not in spec.get("tags", []): problems.append(f"{where}: tags must include lab:true")
        if kind == "monitor":
            text = " ".join(str(spec.get(k, "")) for k in ("name", "message", "escalation_message"))
            if "@" in text: problems.append(f"{where}: no @handles allowed in a monitor (it would notify someone)")
            if (spec.get("options") or {}).get("notification_preset_name"): problems.append(f"{where}: notification presets are not allowed")
        for k, r in REF_RE.findall(json.dumps(spec)):
            if (k, r) not in seen: problems.append(f"{where}: refers to {k}.{r}, which must be defined in an EARLIER file")
        seen.add((kind, ref))
    return problems

def resolve(spec, ids):
    return json.loads(REF_RE.sub(lambda m: str(ids[(m.group(1), m.group(2))]), json.dumps(spec)))

def _state(path=STATE_PATH):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"resources": []}

def _save(state, path): Path(path).write_text(json.dumps(state, indent=2), encoding="utf-8")

def _headers(cfg): return {"DD-API-KEY": cfg.api_key, "DD-APPLICATION-KEY": cfg.app_key}

def plan(defs, state_path=STATE_PATH):
    have = {(r["kind"], r["ref"]) for r in _state(state_path)["resources"]}
    return [f"{'exists ' if (d['kind'], d['ref']) in have else 'create '} {d['kind']:9} {d['ref']:14} {KINDS[d['kind']][2](d['spec'])}" for d in defs]

def apply(cfg, defs, state_path=STATE_PATH, pause=0.3):
    """Create what is missing. Returns (ok, lines). State is saved after EVERY create, so a failure can still be destroyed cleanly."""
    state, out = _state(state_path), []; ids = {(r["kind"], r["ref"]): r["id"] for r in state["resources"]}
    for d in defs:
        key, path = (d["kind"], d["ref"]), KINDS[d["kind"]][0]
        if key in ids:
            out.append(f"exists  {d['kind']}.{d['ref']}"); continue
        code, text = request(cfg, "POST", cfg.api_base + path, _headers(cfg), resolve(d["spec"], ids))
        if not 200 <= code < 300:
            audit.log("apply", "error", kind=d["kind"], ref=d["ref"], http=code); return False, out + [f"FAILED  {d['kind']}.{d['ref']}: HTTP {code}: {text[:300]}  -> {explain(code)}"]
        rid = str(KINDS[d["kind"]][1](json.loads(text))); ids[key] = rid
        state["resources"].append({"kind": d["kind"], "ref": d["ref"], "id": rid, "name": KINDS[d["kind"]][2](d["spec"])}); _save(state, state_path)
        audit.log("apply", "ok", kind=d["kind"], ref=d["ref"]); out.append(f"created {d['kind']}.{d['ref']}  ({rid})"); time.sleep(pause)
    return True, out

def destroy(cfg, state_path=STATE_PATH, pause=0.3):
    """Delete recorded resources in reverse order, after re-checking each still carries the lab marker. Returns (ok, lines)."""
    state, out, ok = _state(state_path), [], True
    for r in reversed(list(state["resources"])):
        item = f"{KINDS[r['kind']][0]}/{r['id']}"; code, text = request(cfg, "GET", cfg.api_base + item, _headers(cfg))
        if code == 404: out.append(f"gone    {r['kind']}.{r['ref']}")
        elif code != 200: ok = False; out.append(f"FAILED  {r['kind']}.{r['ref']}: HTTP {code}: {text[:200]}  -> {explain(code)}"); continue
        elif not has_marker(KINDS[r["kind"]][3](json.loads(text))): ok = False; out.append(f"REFUSED {r['kind']}.{r['ref']}: no lab marker on the live object (not deleted)"); audit.log("destroy", "denied", kind=r["kind"], ref=r["ref"]); continue
        else:
            code, text = request(cfg, "DELETE", cfg.api_base + item, _headers(cfg))
            if code not in (200, 204, 404): ok = False; out.append(f"FAILED  {r['kind']}.{r['ref']}: HTTP {code}: {text[:200]}  -> {explain(code)}"); continue
            out.append(f"deleted {r['kind']}.{r['ref']}"); audit.log("destroy", "ok", kind=r["kind"], ref=r["ref"]); time.sleep(pause)
        state["resources"].remove(r); _save(state, state_path)
    return ok, out

def status(cfg, state_path=STATE_PATH):
    """One line per recorded resource; monitors also show their current state (OK / Alert / No Data)."""
    out = []
    for r in _state(state_path)["resources"]:
        code, text = request(cfg, "GET", f"{cfg.api_base}{KINDS[r['kind']][0]}/{r['id']}", _headers(cfg))
        extra = f"  state: {json.loads(text).get('overall_state', '?')}" if code == 200 and r["kind"] == "monitor" else ""
        out.append(f"{'present' if code == 200 else 'MISSING' if code == 404 else f'HTTP {code}':8} {r['kind']}.{r['ref']}{extra}")
    return out
