"""Capture real waveform frames without running a browser or web server."""
import argparse
import json
from pathlib import Path
import time

from .acquisition import Acquisition, sensor_ports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=60)
    parser.add_argument('--port', help='Espressif serial port; defaults to the only detected board')
    parser.add_argument('--host', help='Use Wi-Fi TCP streaming from this hostname or IPv4 address')
    parser.add_argument('--report', type=Path, default=Path('logs/waveform-capture.json'))
    args = parser.parse_args()
    if args.seconds < 2:
        parser.error('Capture at least two seconds')
    ports = list(sensor_ports().values())
    if args.port and args.host:
        parser.error('Choose --host for Wi-Fi or --port for USB, not both')
    if not args.host and not args.port and len(ports) != 1:
        parser.error(f'Expected one Espressif USB device, found {ports}; specify --port')
    engine = Acquisition()
    try:
        if args.host:
            engine.connect_network(args.host)
        else:
            engine.connect(args.port or ports[0])
        deadline = time.monotonic() + 10
        while engine.latest is None and engine.active and time.monotonic() < deadline:
            time.sleep(0.1)
        if engine.latest is None:
            raise RuntimeError(f'No valid waveform frames: {engine.status}')
        path = engine.start_recording()
        print(f'Recording {path}', flush=True)
        engine.stop_event.wait(args.seconds)
        state = engine.snapshot()
    finally:
        engine.stop()
    keys = ('blocks', 'samples', 'invalid', 'crc_errors', 'bus_errors', 'timing_errors',
            'sequence_gaps', 'bad_frames', 'dropped', 'restarts', 'recording_blocks', 'block_dt', 'sample_dt')
    report = {key: state[key] for key in keys}
    report['recording'] = str(path)
    report['passed'] = (state['recording_blocks'] >= int(args.seconds) - 1
                        and not any(state[key] for key in ('invalid', 'sequence_gaps', 'dropped', 'restarts', 'bad_frames'))
                        and all(abs(dt - 1000) <= 2 for dt in state['block_dt']))
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
