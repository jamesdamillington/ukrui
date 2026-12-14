"""Tests for src/ukrui/runlog.py."""

import csv

import numpy as np

from ukrui.runlog import COLUMNS, RunLog


def test_runlog_appends_rows_under_one_header(tmp_path):
    path = tmp_path / "logs" / "log.csv"

    RunLog(path, "run_a").add("step", "layer", "measure", 1)
    RunLog(path, "run_b").add("step", "layer", "measure", 2)

    rows = list(csv.reader(path.open()))
    assert rows[0] == COLUMNS
    assert [row[2] for row in rows[1:]] == ["run_a", "run_b"]
    assert [row[6] for row in rows[1:]] == ["1", "2"]


def test_runlog_timed_returns_the_result_and_records_time_and_memory(tmp_path):
    log = RunLog(tmp_path / "log.csv", "run")

    result = log.timed("step", "layer", lambda: np.zeros(1_000_000))

    assert result.shape == (1_000_000,)
    rows = {row[5]: float(row[6]) for row in csv.reader((tmp_path / "log.csv").open()) if row[5] != "measure"}
    assert rows["seconds"] >= 0
    assert rows["peak_gb"] > 0.005  # the 8 MB array is counted
