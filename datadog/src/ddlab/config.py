"""Configuration: reads a key file, validates it, NEVER prints a key."""
import os
import re
import stat
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
# Keep the key file OUTSIDE the project and any synced folder: set DD_LAB_ENV_FILE=C:\labs-secrets\dd.env
ENV_FILE = Path(os.environ.get("DD_LAB_ENV_FILE") or (ROOT / ".env"))
SITES = ("datadoghq.com", "us3.datadoghq.com", "us5.datadoghq.com", "datadoghq.eu", "ap1.datadoghq.com", "ap2.datadoghq.com", "uk1.datadoghq.com")
API_KEY_RE, APP_KEY_RE = re.compile(r"^[A-Za-z0-9]{32}$"), re.compile(r"^[A-Za-z0-9_]{32,80}$")

class ConfigError(Exception):
    pass

def synced_folder_problem(path):
    low = str(Path(path).resolve()).lower().replace("\\", "/")
    word = next((w for w in ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "sharepoint") if w in low), None)
    return None if word is None else f"The key file is inside a synced folder ({word}). Move it outside, e.g. C:\\labs-secrets\\dd.env, and set DD_LAB_ENV_FILE."

def load_env_file(path=ENV_FILE):
    if not Path(path).exists(): return {}
    lines = [l.strip() for l in Path(path).read_text(encoding="utf-8-sig").splitlines()]
    return {n.strip(): v.strip().strip('"').strip("'") for n, v in (l.split("=", 1) for l in lines if "=" in l and not l.startswith("#"))}

mask = lambda key: "[hidden]" if key else "(not set)"

class Config:
    def __init__(self, site, api_key, app_key, api_base, intake_base, test_mode=False):
        self.site, self.api_key, self.app_key, self.api_base, self.intake_base, self.test_mode = site, api_key, app_key, api_base, intake_base, test_mode

    @property
    def allowed_hosts(self): return {f"api.{self.site}", f"http-intake.logs.{self.site}"}

def load_config(need=(), env_path=ENV_FILE, environ=None):
    """need: any of 'api' (send logs/events) and 'app' (apply/destroy/status). Raises ConfigError in plain words."""
    environ = os.environ if environ is None else environ
    from .safety import lockdown_active, register_secrets
    if lockdown_active() and not environ.get("DD_LAB_TEST_BASE"): raise ConfigError("LOCKDOWN is ON: all network actions are blocked. Run `python dd.py lockdown off` when you are sure it is safe.")
    if environ is os.environ and Path(env_path).exists() and synced_folder_problem(env_path): raise ConfigError(synced_folder_problem(env_path))
    file_values = load_env_file(env_path); get = lambda k: environ.get(k) or file_values.get(k, "")
    test_base = environ.get("DD_LAB_TEST_BASE", "")      # tests only: a local fake server
    if test_base:
        if not test_base.startswith("http://127.0.0.1"): raise ConfigError("DD_LAB_TEST_BASE may only point to 127.0.0.1.")
        base = test_base.rstrip("/")
        return Config("datadoghq.com", get("DD_API_KEY") or "a" * 32, get("DD_APP_KEY") or "b" * 40, base, base, True)
    site, api_key, app_key = get("DD_SITE").strip(), get("DD_API_KEY"), get("DD_APP_KEY")
    if site not in SITES: raise ConfigError(f"DD_SITE must be one of: {', '.join(SITES)} (the site in your Datadog address, e.g. app.datadoghq.com -> datadoghq.com).")
    for label, key, needed, rx in (("DD_API_KEY", api_key, "api" in need, API_KEY_RE), ("DD_APP_KEY", app_key, "app" in need, APP_KEY_RE)):
        if needed and not key: raise ConfigError(f"{label} is missing in the key file (see `python dd.py where`).")
        if key and not rx.match(key): raise ConfigError(f"{label} does not look right. Copy the WHOLE key once.")
    if api_key and app_key and api_key == app_key: raise ConfigError("Use TWO different keys: an API key and an application key.")
    register_secrets(api_key, app_key)
    return Config(site, api_key, app_key, f"https://api.{site}", f"https://http-intake.logs.{site}")

def env_file_warnings(path=ENV_FILE):
    p = Path(path)
    if p.exists() and os.name == "posix" and stat.S_IMODE(p.stat().st_mode) & 0o077: return [f"Key file is readable by other users. Run: chmod 600 {p}"]
    return []
