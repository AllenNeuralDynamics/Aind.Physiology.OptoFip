"""Parse the parameter block that the Teensy prints after receiving a mode command,
and map it onto aind-data-schema objects.

Teensy output example (after sending "p 15000"):

    p
    Received command p with pulsewidth value 15000

    pulse_frequency: 20.0,
    number_pulse_trains: 5,
    ...
    del4: 50
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any

from aind_data_schema.base import GenericModel
from aind_data_schema.components.stimulus import OptoStimulation, PulseShape
from aind_data_schema_models.units import TimeUnit

_PARAM_RE = re.compile(r"^\s*([A-Za-z][\w ]*?)\s*:\s*(.+?)\s*,?\s*$")

# Keys that map directly onto OptoStimulation fields
OPTO_KEYS = {
    "pulse_frequency",
    "number_pulse_trains",
    "pulse_width",
    "pulse_train_duration",
    "fixed_pulse_train_interval",
    "pulse_train_interval",
    "baseline_duration",
}


def _normalize_key(key: str) -> str:
    """'Signal Ch_Exc' -> 'signal_ch_exc'"""
    return re.sub(r"\s+", "_", key.strip()).lower()


def _parse_value(raw: str) -> Any:
    raw = raw.strip().rstrip(",").strip()
    if raw.lower() in ("true", "false"):
        return raw.lower() == "true"
    if raw.startswith("["):
        return json.loads(raw)
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def parse_teensy_block(lines: list[str]) -> dict[str, Any]:
    """Return {'command': ..., 'received': ..., 'params': {...}} from raw serial lines."""
    result: dict[str, Any] = {"command": None, "received": None, "params": {}}
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("Received command"):
            result["received"] = s
            continue
        m = _PARAM_RE.match(s)
        if m:
            result["params"][_normalize_key(m.group(1))] = _parse_value(m.group(2))
        elif result["command"] is None and not result["params"]:
            result["command"] = s  # echoed command, e.g. "n" or "p"
    return result


def is_block_complete(params: dict[str, Any], last_key: str = "del4") -> bool:
    """The Teensy always ends its parameter dump with del4."""
    return last_key in params


def _as_list(v: Any) -> list:
    return v if isinstance(v, list) else [v]


def trains_per_frequency(params: dict[str, Any]) -> list[int]:
    """number_pulse_trains from the Teensy is the TOTAL across all frequencies
    (e.g. 5 frequencies x 8 = 40). Return the count for each frequency."""
    freqs = _as_list(params["pulse_frequency"])
    total = int(params["number_pulse_trains"])
    if total % len(freqs) != 0:
        raise ValueError(f"number_pulse_trains={total} is not divisible by {len(freqs)} frequencies")
    return [total // len(freqs)] * len(freqs)



def build_opto_stimulation(mode_name: str, params: dict[str, Any]) -> OptoStimulation:
    """Map Teensy parameters to OptoStimulation (stored in StimulusEpoch.code.parameters)."""
    other = {k: v for k, v in params.items() if k not in OPTO_KEYS and k != "exposure_time"}
    return OptoStimulation(
        stimulus_name=mode_name,
        pulse_shape=PulseShape.SQUARE,
        pulse_frequency=[Decimal(str(f)) for f in _as_list(params["pulse_frequency"])],
        number_pulse_trains=trains_per_frequency(params),
        pulse_width=_as_list(params["pulse_width"]),
        pulse_width_unit=TimeUnit.US,  # Teensy reports pulse width in microseconds
        pulse_train_duration=[Decimal(str(d)) for d in _as_list(params["pulse_train_duration"])],
        fixed_pulse_train_interval=bool(params["fixed_pulse_train_interval"]),
        pulse_train_interval=Decimal(str(params["pulse_train_interval"])),
        baseline_duration=Decimal(str(params["baseline_duration"])),
        # DAC levels (12-bit, 0-4095) and timing delays: kept as reported by the Teensy
        other_parameters=GenericModel(**other) if other else None,
        notes=f"Teensy reported number_pulse_trains={params['number_pulse_trains']} in total across all frequencies",
    )


def photometry_exposure_us(params: dict[str, Any]) -> float | None:
    """exposure_time goes to the photometry CMOS DetectorConfig (microseconds)."""
    return params.get("exposure_time")
