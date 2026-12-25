"""AIND v2 session folder naming: <subject_id>_<YYYY-MM-DD_hh-mm-ss>

The folder is passed to Bonsai as RootPath; Bonsai writes fib/, behavior/ and
behavior-videos/ under it, and the GUI adds TeensySerial.csv and the metadata JSON.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

MODALITY_FOLDERS = ("fib", "behavior", "behavior-videos")

# Tokens must not contain underscores or characters that are illegal in file names
_SUBJECT_RE = re.compile(r"^[A-Za-z0-9-]+$")


def validate_subject_id(subject_id: str) -> str:
    subject_id = subject_id.strip()
    if not subject_id:
        raise ValueError("Subject ID is empty")
    if not _SUBJECT_RE.match(subject_id):
        raise ValueError(
            f"Subject ID '{subject_id}' may only contain letters, digits and '-' "
            "(no underscores: they separate the parts of the AIND asset name)"
        )
    return subject_id


def session_name(subject_id: str, start: datetime) -> str:
    return f"{validate_subject_id(subject_id)}_{start.strftime('%Y-%m-%d_%H-%M-%S')}"


def create_session_folder(data_root: str | Path, subject_id: str, start: datetime) -> Path:
    folder = Path(data_root) / session_name(subject_id, start)
    folder.mkdir(parents=True, exist_ok=False)  # never write into an existing session
    for sub in MODALITY_FOLDERS:
        (folder / sub).mkdir()
    return folder
