"""Whether there is a newer footprint-ai: asked to GitHub at most once a day, by the app only (never by the
commit hook or the command line), and only if its menu allows it. The request says nothing about the user, the
version used or the repositories. Nothing is downloaded or installed: the app links to the releases page.

Copyright (C) 2026 The footprint-ai contributors. GNU GPL, version 3 or later.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import footprint_ai as core
import footprint_repos as repos

LATEST = "https://api.github.com/repos/GluonTools/footprint-ai/releases/latest"  # without pre-releases
DOWNLOAD_PAGE = core.REPO_URL + "/releases/latest"
EVERY = 24 * 3600  # seconds
OFF = "FOOTPRINT_NO_UPDATE_CHECK"  # environment variable, for automatic runs


def state_path() -> Path:
    return repos.list_path().parent / "updates.json"  # not in the list: the two are written at different moments


def load() -> dict:
    """{ allowed, checked_at, latest, dismissed }; as new if missing or broken."""
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {"allowed": data.get("allowed", True) is True, "checked_at": data.get("checked_at"),
            "latest": data.get("latest"), "dismissed": data.get("dismissed")}


def change(**values) -> dict:
    data = {**load(), **values}
    core.write_whole(state_path(), json.dumps(data, indent=1) + "\n")
    return data


def parts(text) -> tuple | None:
    """(1, 2, 3) for "1.2.3" or "v1.2.3"; None for anything else (the check's v1 tag is not a release)."""
    found = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", text) if isinstance(text, str) else None
    return tuple(map(int, found.groups())) if found else None


def newer(data: dict, current: str = core.__version__) -> str | None:
    """The version to tell about, if any."""
    found, have = parts(data["latest"]), parts(current)
    return data["latest"] if data["allowed"] and found and have and found > have and data["latest"] != data["dismissed"] else None


def is_due(data: dict, now: float) -> bool:
    """Not asked in the last day. A date in the future (the clock was wrong) does not stop it."""
    at = data["checked_at"]
    return data["allowed"] and OFF not in os.environ and not (isinstance(at, (int, float)) and 0 <= now - at < EVERY)


def fetch() -> bytes:
    request = urllib.request.Request(LATEST, headers={"User-Agent": "footprint-ai", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read(1024 * 1024)


def check() -> dict:
    """Asks now, and keeps the answer. OSError or ValueError when it can't be known (offline: asked again later)."""
    try:
        tag = json.loads(fetch()).get("tag_name")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return change(checked_at=time.time())  # no release published yet
    if parts(tag) is None:
        raise ValueError(f"not a version: {tag!r}")
    return change(checked_at=time.time(), latest=tag[1:] if tag.startswith("v") else tag)
