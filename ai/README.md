# AI Incident Triage (optional, read-only, no extra cost)

Claude reads a redacted summary of the lab's fake incident and writes a triage report: what happened, likely cause, what to do first.

## Cost and account safety
- Uses your **Claude subscription** through the `claude` CLI (`claude` then `/login`). **No API key, no per-token billing.**
- The script removes `ANTHROPIC_API_KEY`, `DD_*`, `OTLAB_*` and `GRAFANA_*` from the child process, so a key can never be picked up by accident.
- Claude is started with **no tools** (`--tools ""`), no saved session and no slash commands: it can only read the text it is given and answer.
- It never touches Datadog or Grafana. It reads only the **offline** evidence file, so it works with no vendor accounts and no keys at all.
- The bundle is redacted and leak-checked before sending; the script refuses to send if anything looks like a secret.
- Subscription usage limits still apply (one short request per run).

## Run it
    python ai/triage.py bundle         # build ai/out/incident_bundle.md (offline)
    python ai/triage.py ask --print-only   # see exactly what will be sent
    python ai/triage.py ask            # send to Claude, save ai/out/triage_report.md
    python ai/triage.py grade          # check the answer against the planted truth
    python ai/triage.py selftest       # offline checks

No `claude` CLI? Open claude.ai, paste `ai/SYSTEM_PROMPT.md`, then paste `ai/out/incident_bundle.md`, and save the answer as `ai/out/triage_report.md`.

Inside Claude Code you can also run the slash command `/triage` (read-only).

## Why it is credible
The lab plants a known cause (v2.3.1 deploy, payment gateway timeouts, fixed by rollback), so `grade` measures whether the AI found it. It is advice for a human, never an automatic action.
