import json
import shutil

from aind_physiology_optofip.config import load_config
from aind_physiology_optofip.instrument_loader import load_latest_instrument


def test_templates_match_config():
    cfg = load_config()
    for rig in cfg.rigs.values():
        t = load_latest_instrument(rig.instrument_pattern, cfg.base_dir)
        assert t.mouse_platform_name() == "mouse_tube_foraging"
        assert t.missing_devices(rig.device_names(cfg.patch_cords)) == []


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



def test_bonsai_config_check(tmp_path):
    from aind_physiology_optofip.check import missing_bonsai_packages

    cfg = load_config()
    missing = missing_bonsai_packages(cfg.bonsai.workflow, tmp_path / "none.config")
    assert "Bonsai.Osc" in missing and "Bonsai.Spinnaker" in missing and "Bonsai.Core" not in missing
    conf = tmp_path / "Bonsai.config"
    conf.write_text("".join(f'<Package id="{m}" version="1.0.0" />' for m in missing))
    assert missing_bonsai_packages(cfg.bonsai.workflow, conf) == []


def test_patch_cords_must_match_rois(tmp_path):
    import pytest
    import yaml

    from aind_physiology_optofip.config import DEFAULT_CONFIG

    raw = yaml.safe_load(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    raw["patch_cords"] = raw["patch_cords"][:3]
    bad = tmp_path / "config.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="one entry per ROI"):
        load_config(bad)
