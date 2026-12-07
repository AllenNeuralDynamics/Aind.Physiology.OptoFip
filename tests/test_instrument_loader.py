import json
import shutil

from aind_physiology_optofip.config import load_config
from aind_physiology_optofip.instrument_loader import load_latest_instrument


def test_templates_match_config():
    cfg = load_config()
    for rig in cfg.rigs.values():
        t = load_latest_instrument(rig.instrument_pattern, cfg.base_dir)
        assert t.mouse_platform_name() == "mouse_tube_foraging"
        assert t.missing_devices(rig.device_names(cfg.patch_cord)) == []


def test_newest_modification_date_wins(tmp_path):
    cfg = load_config()
    src = load_latest_instrument(cfg.rigs["green"].instrument_pattern, cfg.base_dir).path
    raw = json.loads(src.read_text())
    raw["modification_date"] = "2020-01-01"
    (tmp_path / "old_instrument.json").write_text(json.dumps(raw))
    shutil.copy(src, tmp_path / "new_instrument.json")
    t = load_latest_instrument("*_instrument.json", tmp_path)
    assert t.path.name == "new_instrument.json"


def test_copy_to_session(tmp_path):
    cfg = load_config()
    t = load_latest_instrument(cfg.rigs["red"].instrument_pattern, cfg.base_dir)
    dest = t.copy_to(tmp_path)
    assert dest.name == "instrument.json"
    assert dest.read_bytes() == t.path.read_bytes()


def test_mode_commands():
    import pytest
    from aind_physiology_optofip.config import mode_by_name

    cfg = load_config()
    screening = mode_by_name(cfg, "Screening")
    assert screening.build_command(15000) == "p 15000"
    with pytest.raises(ValueError):
        screening.build_command(None)
    seq = mode_by_name(cfg, "1-40Hz sequence")
    assert seq.build_command(None) == "n"
