"""Tests for src/ukrui/__init__.py."""

import os
from pathlib import Path

import ukrui


def test_proj_data_is_set_to_a_folder_holding_the_proj_database(monkeypatch):
    monkeypatch.delenv("PROJ_DATA", raising=False)

    ukrui._set_proj_data()

    assert (Path(os.environ["PROJ_DATA"]) / "proj.db").is_file()


def test_an_existing_proj_data_is_left_alone(monkeypatch):
    monkeypatch.setenv("PROJ_DATA", "/somewhere/else")

    ukrui._set_proj_data()

    assert os.environ["PROJ_DATA"] == "/somewhere/else"
