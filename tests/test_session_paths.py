from datetime import datetime

import pytest

from aind_physiology_optofip.session_paths import create_session_folder, session_name


def test_session_name():
    assert session_name("123456", datetime(2026, 12, 7, 9, 5, 3)) == "123456_2026-12-07_09-05-03"


@pytest.mark.parametrize("bad", ["", "12_34", "ab/cd", "12 34"])
def test_bad_subject_ids(bad):
    with pytest.raises(ValueError):
        session_name(bad, datetime(2026, 12, 7))


def test_create_session_folder(tmp_path):
    start = datetime(2026, 12, 7, 9, 5, 3)
    f = create_session_folder(tmp_path, "123456", start)
    assert sorted(p.name for p in f.iterdir()) == ["behavior", "behavior-videos", "fib"]
    with pytest.raises(FileExistsError):
        create_session_folder(tmp_path, "123456", start)
