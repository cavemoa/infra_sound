#!/usr/bin/env python3
"""Opt-in real-browser/hardware check. Starts a recording on an idle dashboard."""
import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, expect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hardware', action='store_true', required=True,
                        help='Confirm that this check may connect to the sensor and record')
    parser.add_argument('--url', default='http://127.0.0.1:5006')
    args = parser.parse_args()
    Path('logs').mkdir(exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='chrome', headless=True)
        page = browser.new_page(viewport={'width':1600, 'height':1200})
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(args.url)
        page.get_by_role('button', name='USB', exact=True).click()
        page.get_by_role('button', name='Connect', exact=True).click()
        expect(page.get_by_text('Streaming over USB', exact=True)).to_be_visible(timeout=15000)
        page.get_by_role('button', name='Start recording', exact=True).click()
        expect(page.get_by_role('button', name='Stop recording', exact=True)).to_be_visible()
        started = time.monotonic()
        print('Recording from the sensor; waiting for the 60-second FFT window.', flush=True)
        expect(page.get_by_text('Spectrum ready', exact=True)).to_be_visible(timeout=75000)
        while time.monotonic() - started < 65:
            page.wait_for_timeout(1000)
        page.screenshot(path='logs/dashboard-live.png', full_page=True)
        page.close()
        # Wait beyond the configured session-destruction interval. Acquisition
        # must continue after the session's plot callback has been destroyed.
        page = browser.new_page(viewport={'width':1600, 'height':1200})
        page.wait_for_timeout(30000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(args.url)
        expect(page.get_by_role('button', name='Stop recording', exact=True)).to_be_visible(timeout=15000)
        page.get_by_role('button', name='Stop recording', exact=True).click()
        page.get_by_role('button', name='Disconnect / stop replay', exact=True).click()
        expect(page.get_by_role('button', name='Connect', exact=True)).to_be_enabled(timeout=10000)
        page.get_by_label('Replay speed', exact=True).select_option(label='20×')
        page.get_by_role('button', name='Replay recording', exact=True).click()
        expect(page.get_by_text('Replay complete', exact=True)).to_be_visible(timeout=20000)
        expect(page.get_by_text('Spectrum ready', exact=True)).to_be_visible()
        page.get_by_role('button', name='Microbaroms · 0.02–2 Hz', exact=True).click()
        page.get_by_label('FFT window', exact=True).select_option(label='30 seconds')
        expect(page.get_by_text('Spectrum ready', exact=True)).to_be_visible()
        page.screenshot(path='logs/dashboard-replay.png', full_page=True)
        result = dict(page_errors=errors, live_spectrum=True, replay=True,
                      recording_survived_session_close=True)
        Path('logs/browser-check.json').write_text(json.dumps(result, indent=2))
        assert not errors, errors
        browser.close()
        print('Browser and hardware checks passed.')


if __name__ == '__main__':
    main()
