"""Pick the latest instrument.json template for a rig and answer questions about it.

Templates are produced by scripts/*_instrument.py and saved in templates/.
Each rig selects its files with a glob pattern. The newest one (by modification_date, then file mtime) is used as is:
the GUI never rebuilds the instrument per session.
"""

from __future__ import annotations

import json
import shutil
import warnings
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from aind_data_schema.core.instrument import Instrument

MOUSE_PLATFORM_TYPES = {"Tube", "Disc", "Wheel", "Treadmill", "Arena"}


class InstrumentError(Exception):
    pass


@dataclass
class InstrumentTemplate:
    path: Path
    instrument: Instrument
    raw: dict[str, Any]
    warnings: list[str] = field(default_factory=list)

    @property
    def instrument_id(self) -> str:
        return self.instrument.instrument_id

    @property
    def modification_date(self) -> date:
        return self.instrument.modification_date

    @property
    def schema_version(self) -> str:
        return self.raw.get("schema_version", "")

    def component_names(self) -> set[str]:
        """Top-level component names (what active_devices / device_name must match)."""
        return {c["name"] for c in self.raw.get("components", [])}

    def all_device_names(self) -> set[str]:
        """Every named device, including nested ones (camera inside an assembly, etc.)."""
        names: set[str] = set()

        def walk(obj: Any) -> None:
            if isinstance(obj, dict):
                if "object_type" in obj and isinstance(obj.get("name"), str):
                    names.add(obj["name"])
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, list):
                for v in obj:
                    walk(v)

        walk(self.raw.get("components", []))
        return names

    def mouse_platform_name(self) -> str:
        found = [c["name"] for c in self.raw.get("components", []) if c.get("object_type") in MOUSE_PLATFORM_TYPES]
        if len(found) != 1:
            raise InstrumentError(
                f"{self.path.name}: expected exactly one mouse platform "
                f"({', '.join(sorted(MOUSE_PLATFORM_TYPES))}), found {found or 'none'}"
            )
        return found[0]

    def serial_number(self, device_name: str) -> str:
        """serial_number of a named device (e.g. the FIP CMOS passed to Bonsai)."""
        for c in self.raw.get("components", []):
            if c.get("name") == device_name:
                sn = c.get("serial_number")
                if not sn:
                    raise InstrumentError(f"{self.path.name}: '{device_name}' has no serial_number")
                return str(sn)
        raise InstrumentError(f"{self.path.name}: no component named '{device_name}'")

    def missing_devices(self, names: list[str]) -> list[str]:
        known = self.all_device_names()
        return [n for n in names if n not in known]

    def copy_to(self, session_dir: Path) -> Path:
        """Copy the template unchanged into the session folder as instrument.json."""
        dest = Path(session_dir) / "instrument.json"
        shutil.copyfile(self.path, dest)
        return dest


def _installed_schema_version() -> str:
    return Instrument.model_fields["schema_version"].default


def load_latest_instrument(pattern: str, base_dir: str | Path = ".") -> InstrumentTemplate:
    """pattern: glob relative to base_dir, e.g. 'templates/*OptoGreen*_instrument.json'."""
    base_dir = Path(base_dir)
    files = sorted(base_dir.glob(pattern))
    if not files:
        raise InstrumentError(f"No instrument JSON matches {pattern} under {base_dir}")

    candidates: list[InstrumentTemplate] = []
    errors: list[str] = []
    for f in files:
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
            if raw.get("object_type") != "Instrument":
                continue
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # e.g. duplicate 'Bonsai' software names
                inst = Instrument.model_validate(raw)
            candidates.append(InstrumentTemplate(path=f, instrument=inst, raw=raw))
        except Exception as e:  # keep going; report which file is broken
            errors.append(f"{f.name}: {e}")

    if not candidates:
        raise InstrumentError(f"No valid instrument JSON matches {pattern}:\n" + "\n".join(errors))

    latest = max(candidates, key=lambda t: (t.modification_date, t.path.stat().st_mtime))
    latest.warnings.extend(f"Skipped invalid file {e}" for e in errors)

    installed = _installed_schema_version()
    if latest.schema_version != installed:
        latest.warnings.append(
            f"{latest.path.name} has schema_version {latest.schema_version}, "
            f"installed aind-data-schema expects {installed}"
        )
    same_date = [t for t in candidates if t.modification_date == latest.modification_date and t is not latest]
    if same_date:
        latest.warnings.append(
            f"{len(same_date) + 1} templates share modification_date {latest.modification_date}; "
            f"using the newest file {latest.path.name}"
        )
    return latest
