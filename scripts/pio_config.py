"""Generate an ignored C++ header without putting credentials in compiler flags."""
import json
import re
from pathlib import Path

Import("env")  # noqa: F821 - PlatformIO/SCons supplies this.
root = Path(env.subst("$PROJECT_DIR"))
path = root / "config/node.local.json"
if not path.exists():
    raise RuntimeError("Copy config/node.example.json to config/node.local.json and set Wi-Fi/OTA credentials first")
config = json.loads(path.read_text())
if not config.get("ssid") or not config.get("wifi_password") or len(config.get("ota_password", "")) < 16:
    raise RuntimeError("Set Wi-Fi credentials and a unique OTA password of at least 16 characters in config/node.local.json")
if any(config[key].startswith(("YOUR_", "REPLACE_")) for key in ("ssid", "wifi_password", "ota_password")):
    raise RuntimeError("Replace the example placeholders in config/node.local.json before building")
if not re.fullmatch(r"[a-zA-Z0-9-]{1,32}", config.get("hostname", "")):
    raise RuntimeError("hostname must contain 1–32 letters, digits or hyphens")
header = '#pragma once\n// Generated from private config; do not commit.\nnamespace node_config {\n'
for key in ("ssid", "wifi_password", "ota_password", "hostname"):
    header += f'constexpr char {key}[] = {json.dumps(config[key])};\n'
header += '}\n'
output = root / "include/secrets.h"
if not output.exists() or output.read_text() != header:
    output.write_text(header)
output.chmod(0o600)
