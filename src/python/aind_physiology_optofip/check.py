"""Pre-flight check: `uv run optofip-check`

Loads config.yaml and, for each rig, the newest instrument template; shows the FIP camera
serial and Teensy port that would be used, and lists the Teensy boards currently plugged in.
"""

from __future__ import annotations

import sys

from .config import load_config
from .instrument_loader import InstrumentError
from .rig import RigError, list_teensy_ports, load_rig


def main() -> int:
    cfg = load_config()
    ok = True
    print(f"config: {cfg.base_dir / 'config.yaml'}")
    print(f"bonsai: {cfg.bonsai.executable} ({'found' if cfg.bonsai.executable.exists() else 'NOT FOUND'})")
    print(f"workflow: {cfg.bonsai.workflow} ({'found' if cfg.bonsai.workflow.exists() else 'NOT FOUND'})")
    teensies = list_teensy_ports()
    print("Teensy boards connected: " + (", ".join(f"{d} (USB serial {s})" for d, s in teensies) or "none"))
    for name in cfg.rigs:
        print(f"\n[{name}]")
        try:
            rig = load_rig(cfg, name)
            t = rig.instrument
            print(f"  instrument: {t.path.name}  id={t.instrument_id}  date={t.modification_date}")
            print(f"  mouse platform: {t.mouse_platform_name()}")
            print(f"  FIP camera ({rig.settings.detector}): serial {rig.fip_camera_serial}")
            roi = rig.settings.roi_file
            print(f"  ROI file: {roi} ({'found' if roi.is_file() else 'NOT FOUND'})")
            port = rig.teensy_port()
            plugged = any(d == port for d, _ in teensies)
            print(f"  Teensy port: {port} ({'connected' if plugged else 'not connected now'})")
            for w in t.warnings:
                print(f"  warning: {w}")
        except (InstrumentError, RigError) as e:
            ok = False
            print(f"  ERROR: {e}")
    print("\nOK" if ok else "\nPROBLEMS FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
