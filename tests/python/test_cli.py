"""Tests for src/ukrui/cli.py: options reach the right pipeline step."""

import numpy as np
import pytest
import rasterio

from ukrui.cli import main
from ukrui.io import read_bands

from test_pipeline import write_lcm

TAGS = ["--run", "test_run", "--commit", "abc123"]


def test_mask_and_stack_commands_write_tagged_files(tmp_path):
    lcm = write_lcm(tmp_path / "lcm.tif")
    built = tmp_path / "layers" / "built_py.tif"
    arable = tmp_path / "layers" / "arable_py.tif"

    main(["mask", "--lcm", str(lcm), "--codes", "20", "21", "--layer", "built", "--output", str(built), *TAGS])
    main(["mask", "--lcm", str(lcm), "--codes", "4", "--layer", "arable", "--output", str(arable), *TAGS])
    stack = main(["stack", "--layers", f"built={built}", f"arable={arable}",
                  "--style-reference", str(tmp_path / "masks_base.tif"),
                  "--output", str(tmp_path / "masks_base_py.vrt"), *TAGS])

    bands, _ = read_bands(stack)
    assert list(bands) == ["built", "arable"]
    assert bands["built"].sum() == 6 + 2 * 255  # 6 built cells, 2 NoData
    with rasterio.open(built) as src:
        assert src.tags()["RUN"] == "test_run"
        assert src.tags()["GIT_COMMIT"] == "abc123"


def test_raster_steps_need_provenance_and_stack_needs_name_path_pairs(tmp_path, capsys):
    lcm = write_lcm(tmp_path / "lcm.tif")

    with pytest.raises(SystemExit):
        main(["mask", "--lcm", str(lcm), "--codes", "4", "--layer", "a", "--output", str(tmp_path / "a.tif")])
    with pytest.raises(SystemExit):
        main(["stack", "--layers", "no_equals_sign", "--style-reference", "x.tif", "--output", "s.vrt", *TAGS])
    assert "NAME=PATH" in capsys.readouterr().err


def test_labels_command_parses_groups_of_class_codes(tmp_path, capsys):
    lcm = write_lcm(tmp_path / "lcm.tif")
    ids = tmp_path / "ids.tif"
    main(["mask", "--lcm", str(lcm), "--codes", "1", "4", "--layer", "veg", "--output", str(tmp_path / "veg.tif"), *TAGS])
    main(["patches", "--mask", str(tmp_path / "veg.tif"), "--layer", "veg", "--output", str(ids),
          "--area-output", str(tmp_path / "area.tif"), *TAGS])

    labels = main(["labels", "--ids", str(ids), "--lcm", str(lcm), "--groups", "wood=1", "grass=4,5",
                   "--output", str(tmp_path / "labels.csv")])

    assert labels.read_text().splitlines()[0] == "patch_id,wood,grass"
    with pytest.raises(SystemExit):
        main(["labels", "--ids", str(ids), "--lcm", str(lcm), "--groups", "wood=a,b", "--output", "x.csv"])
    assert "NAME=CODE,CODE" in capsys.readouterr().err
