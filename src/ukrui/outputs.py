"""Output file names and provenance tags for the Python pipeline.

While Python outputs are checked against R's, each file name carries a
suffix (config python.output_suffix, "_py") so it sits beside R's file
without overwriting it, and each GeoTIFF records who made it, from which
commit and for which run (decided 2026-12-14).
"""

import subprocess
from datetime import datetime, timezone
from pathlib import Path

PRODUCER = "ukrui python"


def output_file(folder: str | Path, name: str, suffix: str = "", extension: str = ".tif") -> Path:
    """Path of an output: folder/<name><suffix><extension>, e.g.
    neighbourhood/masks_base_py.tif. name is R's name for the same layer."""
    return Path(folder) / f"{name}{suffix}{extension}"


def git_commit(repo: str | Path = ".") -> str:
    """The commit checked out in repo, with "-dirty" if tracked files have
    uncommitted changes (the outputs then match no commit exactly), or
    "unknown" outside a git checkout (e.g. code copied to a cluster)."""
    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()

    try:
        commit = git("rev-parse", "HEAD")
        dirty = git("status", "--porcelain", "--untracked-files=no") != ""
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"
    return f"{commit}-dirty" if dirty else commit


def provenance_tags(run_name: str, commit: str, created: datetime | None = None) -> dict[str, str]:
    """GeoTIFF metadata tags saying a file was made by the Python pipeline.

    Args:
        run_name: config run, e.g. london_se_rui_2022.
        commit: from git_commit().
        created: time of writing; None uses now (UTC).
    """
    created = created or datetime.now(timezone.utc)
    return {
        "PRODUCER": PRODUCER,
        "GIT_COMMIT": commit,
        "RUN": run_name,
        "CREATED": created.isoformat(timespec="seconds"),
    }
