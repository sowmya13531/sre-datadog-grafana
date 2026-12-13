"""Configuration: reads a small key file, validates it, NEVER prints the token."""
import base64
import os
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
# Keep the key file OUTSIDE the project and any synced folder: set OTLAB_ENV_FILE=C:\labs-secrets\otlab.env
ENV_FILE = Path(os.environ.get("OTLAB_ENV_FILE") or (ROOT / ".env"))
ENDPOINT_RE, ID_RE, TOKEN_RE = (re.compile(r"^https://otlp-gateway-[a-z0-9-]+\.grafana\.net/otlp/?$"), re.compile(r"^\d{4,12}$"), re.compile(r"^glc_[A-Za-z0-9+/=_-]{20,}$"))

class ConfigError(Exception):
    pass

def synced_folder_problem(path):
    low = str(Path(path).resolve()).lower().replace("\\", "/")
    word = next((w for w in ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "sharepoint") if w in low), None)
    return None if word is None else f"The key file is inside a synced folder ({word}). Move it outside, e.g. C:\\labs-secrets\\otlab.env, and set OTLAB_ENV_FILE."

def load_env_file(path=ENV_FILE):
    if not Path(path).exists(): return {}
    lines = [l.strip() for l in Path(path).read_text(encoding="utf-8-sig").splitlines()]
    return {n.strip(): v.strip().strip('"').strip("'") for n, v in (l.split("=", 1) for l in lines if "=" in l and not l.startswith("#"))}

mask = lambda token: "[hidden]" if token else "(not set)"

class Config:
    def __init__(self, endpoint, instance_id, token, test_mode=False):
        self.endpoint, self.instance_id, self.token, self.test_mode = endpoint.rstrip("/"), instance_id, token, test_mode

    @property
    def auth_header(self): return "Basic " + base64.b64encode(f"{self.instance_id}:{self.token}".encode()).decode()

def load_config(env_path=ENV_FILE, environ=None):
    """Raises ConfigError in plain words."""
    environ = os.environ if environ is None else environ
    from .safety import lockdown_active, register_secrets
    test_base = environ.get("OTLAB_TEST_BASE", "")      # tests only: a local fake receiver
    if lockdown_active() and not test_base: raise ConfigError("LOCKDOWN is ON: all network actions are blocked. Run `python otlab.py lockdown off` when you are sure it is safe.")
    if test_base:
        if not test_base.startswith("http://127.0.0.1"): raise ConfigError("OTLAB_TEST_BASE may only point to 127.0.0.1.")
        return Config(test_base, "123456", "glc_" + "t" * 24, True)
    if environ is os.environ and Path(env_path).exists() and synced_folder_problem(env_path): raise ConfigError(synced_folder_problem(env_path))
    values = load_env_file(env_path); get = lambda k: environ.get(k) or values.get(k, "")
    endpoint, instance_id, token = get("GC_OTLP_ENDPOINT").strip(), get("GC_INSTANCE_ID").strip(), get("GC_TOKEN").strip()
    if not ENDPOINT_RE.match(endpoint): raise ConfigError("GC_OTLP_ENDPOINT must look like https://otlp-gateway-prod-<region>.grafana.net/otlp (copy it from Grafana Cloud > Connections > OpenTelemetry).")
    if not ID_RE.match(instance_id): raise ConfigError("GC_INSTANCE_ID must be the number shown next to the endpoint (4 to 12 digits).")
    if not TOKEN_RE.match(token): raise ConfigError("GC_TOKEN does not look like a Grafana Cloud token (glc_...). Create a new one; copy the WHOLE token once.")
    register_secrets(token, Config(endpoint, instance_id, token).auth_header.split(" ", 1)[1]); return Config(endpoint, instance_id, token)
