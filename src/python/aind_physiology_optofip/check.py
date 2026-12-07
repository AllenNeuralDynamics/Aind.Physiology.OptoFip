"""Pre-flight check: `uv run optofip-check`

Loads config.yaml and, for each rig, the newest instrument template, then reports
anything that would stop a session (missing devices, missing mouse platform, ...).
"""

from __future__ import annotations

import sys

from .config import load_config
from .instrument_loader import InstrumentError, load_latest_instrument


def main() -> int:
    cfg = load_config()
    ok = True
    print(f"config: {cfg.base_dir / 'config.yaml'}")
    print(f"bonsai: {cfg.bonsai.executable} ({'found' if cfg.bonsai.executable.exists() else 'NOT FOUND'})")
    print(f"workflow: {cfg.bonsai.workflow} ({'found' if cfg.bonsai.workflow.exists() else 'NOT FOUND'})")
    for name, rig in cfg.rigs.items():
        print(f"\n[{name}]")
        try:
            t = load_latest_instrument(rig.instrument_pattern, cfg.base_dir)
            print(f"  instrument: {t.path.name}  id={t.instrument_id}  date={t.modification_date}")
            print(f"  mouse platform: {t.mouse_platform_name()}")
            missing = t.missing_devices(rig.device_names(cfg.patch_cord))
            if missing:
                ok = False
                print(f"  MISSING devices (fix config.yaml or the instrument): {missing}")
            for w in t.warnings:
                print(f"  warning: {w}")
        except InstrumentError as e:
            ok = False
            print(f"  ERROR: {e}")
    print("\nOK" if ok else "\nPROBLEMS FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
