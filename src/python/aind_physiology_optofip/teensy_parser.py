"""Parse the parameter dump that the Teensy prints after a mode command
(src/teensy/Serial_Lchika_Teensy_FIP_Opto_1cam_5) and map it onto aind-data-schema.

The sketch prints two formats:

  o, p, q, n, u, w, c, z          r, m, v, f
  ----------------------          ----------------------
  pulse_frequency: 20.0,          OptoTrialN: 40
  number_pulse_trains: 40,        PulseW(um): 5000
  pulse_width: 5000,              OptoDuration(s): 0.50
  ...                             ...
  exposure_time: 15150,           del1: 15150
  del4: 50                        del4: 50

Both end with "del4", which marks the end of the block.
"""

from __future__ import annotations

import json
import math
import re
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

from aind_data_schema.base import GenericModel
from aind_data_schema.components.stimulus import OptoStimulation, PulseShape
from aind_data_schema_models.units import TimeUnit

if TYPE_CHECKING:
    from .config import ModeSettings

_PARAM_RE = re.compile(r"^\s*([A-Za-z][^:]*?)\s*:\s*(.+?)\s*,?\s*$")

# Second print format -> names used by the first format / OptoStimulation
ALIASES = {
    "optotrialn": "number_pulse_trains",
    "pulsew(um)": "pulse_width",
    "optoduration(s)": "pulse_train_duration",
    "optointerval(s)": "pulse_train_interval",
    "optobase(s)": "baseline_duration",
    "functional_ch_exc": "signal_ch_exc",
    "del1": "exposure_time",
}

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
    """'Signal Ch_Exc' -> 'signal_ch_exc', 'PulseW(um)' -> 'pulse_width'"""
    k = re.sub(r"\s+", "_", key.strip()).lower()
    return ALIASES.get(k, k)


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
    """Return {'command', 'received', 'header', 'params'} from raw serial lines."""
    result: dict[str, Any] = {
        "command": None,
        "received": None,
        "header": None,
        "firmware_version": None,
        "params": {},
    }
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("Received") or s.startswith("but the pulsewitdh"):
            result["received"] = s if result["received"] is None else f"{result['received']} / {s}"
            continue
        m = _PARAM_RE.match(s)
        if m:
            key, value = _normalize_key(m.group(1)), _parse_value(m.group(2))
            if key == "firmware_version":
                result["firmware_version"] = str(m.group(2)).strip().rstrip(",")
            else:
                result["params"][key] = value
        elif result["command"] is None and not result["params"] and len(s) == 1:
            result["command"] = s  # echoed command letter
        elif result["header"] is None and not result["params"]:
            result["header"] = s  # e.g. "OptoStim20Hz_____________"
    return result


def is_block_complete(params: dict[str, Any], last_key: str = "del4") -> bool:
    """Every mode that prints parameters ends with del4."""
    return last_key in params


def _as_list(v: Any) -> list:
    return v if isinstance(v, list) else [v]


def _conditions(params: dict[str, Any], mode: "ModeSettings") -> tuple[list, list]:
    freqs = _as_list(params.get("pulse_frequency", mode.pulse_frequency_hz))
    if freqs == [None]:
        raise ValueError(f"{mode.name}: pulse_frequency not reported; set pulse_frequency_hz in config.yaml")
    durations = _as_list(params["pulse_train_duration"])
    return freqs, durations


def trains_per_condition(params: dict[str, Any], mode: "ModeSettings") -> list[int]:
    """number_pulse_trains (OptoTrialN) per condition, following the sketch's loop structure."""
    n = int(params["number_pulse_trains"])
    freqs, durations = _conditions(params, mode)
    n_cond = max(len(freqs), len(durations))
    if mode.trains_rule == "each_condition":  # "n": every trial loop runs 1, 5, 10, 20, 40 Hz
        return [n] * n_cond
    if mode.trains_rule == "cycle":  # "u", "w": trial k uses condition k % n_cond
        return [len(range(i, n, n_cond)) for i in range(n_cond)]
    return [n]


def pulses_per_train_n(duration_s: float, freqs: list) -> list[int]:
    """Pulses the sketch's mode "n" delivers per train: the train is rounded to 50 ms FIP cycles,
    each full or partial period starts with one pulse (40 Hz: 2 pulses per cycle)."""
    cycles = int(float(duration_s) * 20 + 0.5)
    return [2 * cycles if float(f) > 20 else math.ceil(cycles * float(f) / 20) for f in freqs]


def build_opto_stimulation(mode: "ModeSettings", params: dict[str, Any]) -> OptoStimulation:
    """Map Teensy parameters to OptoStimulation (stored in StimulusEpoch.code.parameters)."""
    freqs, durations = _conditions(params, mode)
    other = {k: v for k, v in params.items() if k not in OPTO_KEYS and k != "exposure_time"}
    other.update(mode.extra_parameters)
    return OptoStimulation(
        stimulus_name=mode.name,
        pulse_shape=PulseShape.SQUARE,
        pulse_frequency=[Decimal(str(f)) for f in freqs],
        number_pulse_trains=trains_per_condition(params, mode),
        pulse_width=_as_list(params["pulse_width"]),
        pulse_width_unit=TimeUnit.US,  # the sketch uses microseconds
        pulse_train_duration=[Decimal(str(d)) for d in durations],
        fixed_pulse_train_interval=bool(params.get("fixed_pulse_train_interval", True)),
        pulse_train_interval=Decimal(str(params["pulse_train_interval"])),
        baseline_duration=Decimal(str(params["baseline_duration"])),
        # DAC levels (12-bit, 0-4095), timing delays and mode-specific extras
        other_parameters=GenericModel.model_validate(other) if other else None,
        notes=_notes(mode, params, freqs, durations),
    )


def _notes(mode: "ModeSettings", params: dict[str, Any], freqs: list, durations: list) -> str:
    notes = f"Teensy command '{mode.command}', OptoTrialN={params['number_pulse_trains']} ({mode.trains_rule})"
    if mode.trains_rule == "each_condition" and len(durations) == 1:
        d = float(durations[0])
        pulses = pulses_per_train_n(d, freqs)
        if any(abs(p - float(f) * d) > 1e-6 for p, f in zip(pulses, freqs)):
            notes += (
                f"; train shorter than some pulse periods: pulses per train {pulses} "
                f"at {[float(f) for f in freqs]} Hz, one pulse at the start of each (partial) period, not evenly spread"
            )
    return notes


def photometry_exposure_us(params: dict[str, Any]) -> Optional[int]:
    """exposure_time (del1) goes to the photometry CMOS DetectorConfig, in microseconds."""
    return params.get("exposure_time")


def expected_duration_s(params: dict[str, Any], mode: "ModeSettings") -> Optional[float]:
    """Rough session length for an opto mode: baseline + trials x (train + interval)."""
    try:
        n_trains = sum(trains_per_condition(params, mode))
        durations = _as_list(params["pulse_train_duration"])
        mean_train = sum(durations) / len(durations)
        return float(params["baseline_duration"]) + n_trains * (mean_train + float(params["pulse_train_interval"]))
    except (KeyError, ValueError, ZeroDivisionError):
        return None
