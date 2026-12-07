from decimal import Decimal

import pytest

from aind_physiology_optofip.teensy_parser import (
    build_opto_stimulation,
    is_block_complete,
    parse_teensy_block,
    photometry_exposure_us,
)

SEQUENCE_N = """n
Received command n without pulsewidth value

pulse_frequency: [1.0, 5.0, 10.0, 20.0, 40.0],
number_pulse_trains: 40,
pulse_width: 5000,
pulse_train_duration: 0.50,
fixed_pulse_train_interval: true,
pulse_train_interval: 29.50,
baseline_duration: 120,
Signal Ch_Exc: 4095,
Isosbestic Ch_Exc: 4095,
OptoStim: 4095,
exposure_time: 15150,
del2: 1166,
del3: 300,
del4: 50



"""

SCREENING_P = """p
Received command p with pulsewidth value 15000

pulse_frequency: 20.0,
number_pulse_trains: 5,
pulse_width: 15000,
pulse_train_duration: 2.00,
fixed_pulse_train_interval: true,
pulse_train_interval: 28.00,
baseline_duration: 120,
Signal Ch_Exc: 4095,
Isosbestic Ch_Exc: 4095,
OptoStim: 4095,
exposure_time: 15150,
del2: 1166,
del3: 300,
del4: 50
"""


def test_sequence_mode():
    r = parse_teensy_block(SEQUENCE_N.splitlines())
    assert r["command"] == "n"
    assert is_block_complete(r["params"])
    o = build_opto_stimulation("1-40Hz sequence", r["params"])
    assert o.pulse_frequency == [Decimal(x) for x in ("1.0", "5.0", "10.0", "20.0", "40.0")]
    assert o.number_pulse_trains == [8, 8, 8, 8, 8]  # 40 trials in total
    assert o.pulse_width == [5000] and o.pulse_width_unit.value == "microsecond"
    assert photometry_exposure_us(r["params"]) == 15150


def test_screening_mode():
    r = parse_teensy_block(SCREENING_P.splitlines())
    assert r["command"] == "p"
    o = build_opto_stimulation("Screening", r["params"])
    assert o.number_pulse_trains == [5]
    assert o.pulse_width == [15000]
    assert o.other_parameters.model_dump()["optostim"] == 4095


def test_incomplete_block():
    lines = SCREENING_P.splitlines()[:6]
    assert not is_block_complete(parse_teensy_block(lines)["params"])


def test_indivisible_trials_rejected():
    params = parse_teensy_block(SEQUENCE_N.splitlines())["params"] | {"number_pulse_trains": 41}
    with pytest.raises(ValueError):
        build_opto_stimulation("bad", params)
