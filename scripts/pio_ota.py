#!/usr/bin/env python3
"""Use the installed Espressif uploader without putting the password in argv."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def health(host):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f'http://{host}/health', timeout=2) as response:
        return json.load(response)


def upload(image):
    config = json.loads((ROOT / 'config/node.local.json').read_text())
    host = os.environ.get('INFR_NODE_HOST', config['host'])
    address = socket.gethostbyname(host)
    before = health(address)
    if before.get('pending_verification') or not before.get('ota_ready'):
        raise RuntimeError('Node is not yet ready for OTA; allow its startup self-test to finish')
    if not Path(image).is_file():
        raise RuntimeError('Firmware image does not exist; build it first')
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        route.connect((address, 3232))
        local_address = route.getsockname()[0]
    core = Path(os.environ.get('PLATFORMIO_CORE_DIR', Path.home() / '.platformio'))
    uploader = core / 'packages/framework-arduinoespressif32/tools/espota.py'
    spec = importlib.util.spec_from_file_location('infr_espota', uploader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    print(f"Uploading to {host} ({address}); callback {local_address}:3233. Acquisition will pause.", flush=True)
    # Password stays in Python memory: it is not a shell argument or build flag.
    result = module.main(['-i', address, '-I', local_address, '-p', '3232', '-P', '3233',
                          '-a', config['ota_password'], '-f', str(image)])
    if result:
        return result
    print('Image transferred. Waiting for reboot and local sensor validation…', flush=True)
    deadline = time.monotonic() + 50
    after = None
    while time.monotonic() < deadline:
        time.sleep(1)
        try:
            after = health(address)
        except (OSError, ValueError):
            continue
        if (after.get('boot') != before.get('boot') and after.get('partition') != before.get('partition')
                and not after.get('pending_verification') and after.get('good_blocks', 0) >= 3
                and after.get('ota_state') == 2):  # ESP_OTA_IMG_VALID
            print(f"OTA verified: firmware {after['firmware']}, build {after['build']}, partition {after['partition']}.")
            return 0
    raise RuntimeError('Upload was sent, but the new partition did not pass post-reboot verification; inspect /health or use USB recovery')


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise RuntimeError('Usage: pio_ota.py path/to/firmware.bin (normally invoked by PlatformIO)')
        raise SystemExit(upload(sys.argv[1]))
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        print(f'OTA failed: {exc}', file=sys.stderr)
        raise SystemExit(1)
