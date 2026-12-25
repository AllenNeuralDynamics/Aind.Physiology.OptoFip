"""Pre-flight check: `uv run optofip-check`

Loads config.yaml and, for each rig, the newest instrument template; shows the FIP camera
serial and Teensy port that would be used, and lists the Teensy boards currently plugged in.
"""

from __future__ import annotations

import sys

import os
import re
import shutil
from pathlib import Path

from .config import load_config

# assemblies that ship inside another package or with .NET
_BUILTIN = {"mscorlib", "System", "Bonsai.Core", "OpenCV.Net"}


def missing_bonsai_packages(workflow: Path, bonsai_config: Path) -> list[str]:
    """Assemblies the workflow references (xmlns ...;assembly=X) that Bonsai.config does not install."""
    wf = workflow.read_text(encoding="utf-8-sig")
    needed = set(re.findall(r'xmlns:\w+="clr-namespace:[^;"]+;assembly=([^"]+)"', wf)) - _BUILTIN
    cfg = bonsai_config.read_text(encoding="utf-8-sig") if bonsai_config.exists() else ""
    installed = set(re.findall(r'<Package id="([^"]+)"', cfg))
    return sorted(a for a in needed if a not in installed)
from .instrument_loader import InstrumentError
from .rig import RigError, list_teensy_ports, load_rig


def spinnaker_sdk_dir() -> str | None:
    """Folder of an installed FLIR/Teledyne Spinnaker SDK (Windows), if any."""
    roots = [os.environ.get("ProgramFiles", r"C:\Program Files")]
    for root in roots:
        for vendor in ("Teledyne", "FLIR Systems", "Teledyne FLIR"):
            d = Path(root) / vendor / "Spinnaker"
            if d.is_dir():
                return str(d)
    return None


def main() -> int:
    cfg = load_config()
    ok = True
    print(f"config: {cfg.base_dir / 'config.yaml'}")
    print(f"bonsai: {cfg.bonsai.executable} ({'found' if cfg.bonsai.executable.exists() else 'NOT FOUND'})")
    print(f"workflow: {cfg.bonsai.workflow} ({'found' if cfg.bonsai.workflow.exists() else 'NOT FOUND'})")
    if cfg.bonsai.workflow.exists():
        missing = missing_bonsai_packages(cfg.bonsai.workflow, cfg.base_dir / ".bonsai" / "Bonsai.config")
        if missing:
            ok = False
            print(f"  MISSING in .bonsai/Bonsai.config (needed by the workflow): {', '.join(missing)}")
    ffmpeg = shutil.which("ffmpeg")
    print(f"ffmpeg (needed by Bonsai.FFmpeg): {ffmpeg or 'NOT FOUND on PATH'}")
    if not ffmpeg:
        ok = False
    if sys.platform == "win32":
        sdk = spinnaker_sdk_dir()
        print(f"Spinnaker SDK 1.29 (needed by Bonsai.Spinnaker 0.7.1): {sdk or 'NOT FOUND'}")
        if not sdk:
            ok = False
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
