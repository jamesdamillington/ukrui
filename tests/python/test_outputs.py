"""Tests for src/ukrui/outputs.py: output names and provenance tags."""

import subprocess
from datetime import datetime, timezone
from pathlib import Path

from ukrui.outputs import PRODUCER, git_commit, output_file, provenance_tags


def test_output_file_adds_the_suffix_before_the_extension():
    assert output_file("d/nb", "masks_base", "_py") == Path("d/nb/masks_base_py.tif")
    assert output_file("d/nb", "masks_base") == Path("d/nb/masks_base.tif")
    assert output_file("out", "zone_composition", "_py", ".csv") == Path("out/zone_composition_py.csv")


def test_provenance_tags_name_producer_commit_run_and_time():
    created = datetime(2026, 12, 14, 15, 30, tzinfo=timezone.utc)

    tags = provenance_tags("london_se_rui_2022", "abc123", created)

    assert tags == {
        "PRODUCER": PRODUCER,
        "GIT_COMMIT": "abc123",
        "RUN": "london_se_rui_2022",
        "CREATED": "2026-12-14T15:30:00+00:00",
    }


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_git_commit_marks_uncommitted_changes_and_unknown_outside_git(tmp_path):
    assert git_commit(tmp_path) == "unknown"

    git(tmp_path, "init", "-q")
    (tmp_path / "f.txt").write_text("a")
    git(tmp_path, "add", "f.txt")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "c")
    clean = git_commit(tmp_path)
    assert len(clean) == 40

    (tmp_path / "untracked.txt").write_text("ignored")  # untracked files do not count
    assert git_commit(tmp_path) == clean
    (tmp_path / "f.txt").write_text("b")
    assert git_commit(tmp_path) == f"{clean}-dirty"
