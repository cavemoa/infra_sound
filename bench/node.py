"""Non-secret node defaults and read-only status for the local bench dashboard."""
import json
from pathlib import Path
import urllib.request


def default_host():
    path = Path(__file__).resolve().parents[1] / 'config/node.local.json'
    try:
        return json.loads(path.read_text()).get('host', 'infrasound-nply.local')
    except (OSError, ValueError):
        return 'infrasound-nply.local'


def health(host, timeout=2):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://{host}/health', timeout=timeout) as response:
        data = json.load(response)
    return data
