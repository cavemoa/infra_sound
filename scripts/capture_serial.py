#!/usr/bin/env python3
"""Capture bench CSV using PlatformIO's Python (which includes pyserial)."""

import argparse
import glob
import json
import pathlib
import time

import serial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_*-if00")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--output", type=pathlib.Path, default=pathlib.Path("logs/bench.txt"))
    args = parser.parse_args()
    ports = glob.glob(args.port)
    if len(ports) != 1:
        parser.error(f"Expected exactly one port matching {args.port!r}, found {ports}")
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with serial.Serial(port=None, baudrate=115200, timeout=1) as device:
        device.dtr = False
        device.rts = False
        device.port = ports[0]
        device.open()
        deadline = time.monotonic() + args.seconds
        with args.output.open("w") as output:
            while time.monotonic() < deadline:
                line = device.readline().decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                output.write(line + "\n")
                output.flush()
                print(line, flush=True)
                fields = line.split(",")
                if len(fields) == 14:
                    try:
                        rows.append([int(x) for x in fields[:9]] + [float(x) for x in fields[9:]])
                    except ValueError:
                        pass
    if not rows:
        print("FAIL: no sensor summaries received")
        return 1
    intervals = [row[2] for row in rows if row[2] != 0]
    gaps = sum(b[0] != a[0] + 1 for a, b in zip(rows, rows[1:]))
    result = {
        "summaries": len(rows),
        "valid_samples": sum(row[3] for row in rows),
        "crc_errors": sum(row[4] for row in rows),
        "bus_errors": sum(row[5] for row in rows),
        "overruns": sum(row[6] for row in rows),
        "summary_sequence_gaps": gaps,
        "block_interval_us_min": min(intervals) if intervals else None,
        "block_interval_us_max": max(intervals) if intervals else None,
        "sample_interval_us_min": min(row[7] for row in rows),
        "sample_interval_us_max": max(row[8] for row in rows),
        "pressure_pa_min": min(row[10] for row in rows),
        "pressure_pa_max": max(row[11] for row in rows),
    }
    result["passed"] = (
        len(rows) >= 2 and gaps == 0
        and all(row[3] == 100 and row[4] == row[5] == row[6] == 0 for row in rows)
        and all(abs(interval - 1_000_000) <= 2000 for interval in intervals)
    )
    args.output.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
