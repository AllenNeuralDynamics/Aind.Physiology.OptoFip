from decimal import Decimal

from aind_physiology_optofip.config import load_config
from aind_physiology_optofip.teensy_parser import (
    build_opto_stimulation,
    expected_duration_s,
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


M_FORMAT = """m
Received command m with pulsewidth value 10000

OptoStim20Hz_____________
OptoTrialN: 25
PulseW(um): 10000
OptoDuration(s): 0.50
OptoInterval(s): 29.50
OptoBase(s): 120
Functional Ch_Exc: 4095
Isosbestic Ch_Exc: 4095
OptoStim: 4095
del1: 15150
del2: 1166
del3: 300
del4: 50
"""

U_FORMAT = """u
Received command u without pulsewidth value

pulse_frequency: 20.0,
number_pulse_trains: 40,
pulse_width: 5000,
pulse_train_duration: [0.05, 0.10, 0.25, 0.50, 1.00, 2.00],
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


def _mode(letter):
    cfg = load_config()
    return next(m for m in cfg.modes if m.command == letter)


def test_sequence_mode_n():
    r = parse_teensy_block(SEQUENCE_N.splitlines())
    assert r["command"] == "n"
    assert is_block_complete(r["params"])
    o = build_opto_stimulation(_mode("n"), r["params"])
    assert o.pulse_frequency == [Decimal(x) for x in ("1.0", "5.0", "10.0", "20.0", "40.0")]
    # the sketch runs all five frequencies in every trial loop
    assert o.number_pulse_trains == [40, 40, 40, 40, 40]
    assert o.pulse_width == [5000] and o.pulse_width_unit.value == "microsecond"
    assert photometry_exposure_us(r["params"]) == 15150
    assert expected_duration_s(r["params"], _mode("n")) == 120 + 200 * 30


def test_p_mode():
    r = parse_teensy_block(SCREENING_P.splitlines())
    assert r["command"] == "p"
    o = build_opto_stimulation(_mode("p"), r["params"])
    assert o.number_pulse_trains == [5]
    assert o.pulse_width == [15000]
    assert o.other_parameters.model_dump()["optostim"] == 4095


def test_second_print_format_m():
    r = parse_teensy_block(M_FORMAT.splitlines())
    assert r["header"].startswith("OptoStim20Hz")
    p = r["params"]
    assert p["number_pulse_trains"] == 25 and p["pulse_width"] == 10000 and p["exposure_time"] == 15150
    o = build_opto_stimulation(_mode("m"), p)
    assert o.pulse_frequency == [Decimal("20.0")]  # from config: not printed by "m"
    assert o.other_parameters.model_dump()["optostim_amplitudes_dac"] == [500, 1000, 2000, 3000, 4095]


def test_duration_sweep_u_cycles():
    r = parse_teensy_block(U_FORMAT.splitlines())
    o = build_opto_stimulation(_mode("u"), r["params"])
    assert len(o.pulse_train_duration) == 6
    assert o.number_pulse_trains == [7, 7, 7, 7, 6, 6]  # 40 trials, trial k uses duration k % 6


def test_incomplete_block():
    lines = SCREENING_P.splitlines()[:6]
    assert not is_block_complete(parse_teensy_block(lines)["params"])


def test_pulse_width_limits():
    import pytest as _pytest

    assert _mode("p").build_command(15000) == "p15000"
    assert _mode("p").build_command(None) == "p"
    assert _mode("p").build_command(0) == "p"  # 0 = sketch default
    with _pytest.raises(ValueError):
        _mode("v").build_command(8000)  # 40 Hz: del1 - 2*PulseW must stay >= 0
    with _pytest.raises(ValueError):
        _mode("n").build_command(100)  # "n" needs PulseW >= del3 (300)
    assert _mode("w").build_command(5000) == "w"  # fixed 1 ms in the sketch


def test_stim_duration_in_command():
    import pytest as _pytest

    assert _mode("p").build_command(None, None, 2.0) == "p0,0,2"
    assert _mode("p").build_command(15000, 20, 1.5) == "p15000,20,1.5"
    assert _mode("p").build_command(15000, 20, 0) == "p15000,20"  # 0 = sketch default
    assert _mode("u").build_command(None, 6, 2.0) == "u0,6"  # duration sweep: no override
    assert _mode("c").build_command(None, None, 2.0) == "c"
    with _pytest.raises(ValueError):
        _mode("r").build_command(None, None, 0.5)  # 1 Hz needs >= 1 s for one pulse
    with _pytest.raises(ValueError):
        _mode("p").build_command(None, None, 30)  # must stay below the 30 s trial


def test_trials_in_command():
    assert _mode("p").build_command(None, 20) == "p0,20"
    assert _mode("p").build_command(15000, 20) == "p15000,20"
    assert _mode("n").build_command(5000, 8) == "n5000,8"
    assert _mode("m").default_trials == 25
    assert _mode("c").build_command(None, 20) == "c"  # photometry only: no trial number
    import pytest as _pytest

    with _pytest.raises(ValueError):
        _mode("p").build_command(None, 0)


FW_REPLY = """p
firmware_version: 1.1.0
Received trial number 20

Received command p with pulsewidth value 15000

pulse_frequency: 20.0,
number_pulse_trains: 20,
pulse_width: 15000,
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


def test_firmware_version_and_trial_override_reply():
    r = parse_teensy_block(FW_REPLY.splitlines())
    assert r["firmware_version"] == "1.1.0"
    assert "firmware_version" not in r["params"]
    assert "Received trial number 20" in r["received"]
    o = build_opto_stimulation(_mode("p"), r["params"])
    assert o.number_pulse_trains == [20]
    assert "firmware_version" not in o.other_parameters.model_dump()


def test_mode_n_short_trains():
    from aind_physiology_optofip.teensy_parser import pulses_per_train_n

    assert _mode("n").build_command(None, 8, 0.5) == "n0,8,0.5"
    assert _mode("n").build_command(None, 8, 0.05) == "n0,8,0.05"
    f = [1.0, 5.0, 10.0, 20.0, 40.0]
    # counts checked against the sketch running on the host stub
    assert pulses_per_train_n(0.5, f) == [1, 3, 5, 10, 20]
    assert pulses_per_train_n(0.2, f) == [1, 1, 2, 4, 8]
    assert pulses_per_train_n(0.05, f) == [1, 1, 1, 1, 2]
    assert pulses_per_train_n(1.0, f) == [1, 5, 10, 20, 40]
    params = parse_teensy_block(SEQUENCE_N.splitlines())["params"]
    params["pulse_train_duration"] = 0.5
    o = build_opto_stimulation(_mode("n"), params)
    assert "[1, 3, 5, 10, 20]" in o.notes and "not evenly spread" in o.notes
    params["pulse_train_duration"] = 1.0
    assert "not evenly" not in build_opto_stimulation(_mode("n"), params).notes
