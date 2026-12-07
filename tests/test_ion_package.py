"""Tests for tools/ion_package.py: the zip uploaded to Cesium ion as a 3D Tiles asset.

The tileset is built the same way as in tests/test_lod2.py (synthetic inline CityGML, no heat
data), then packaged with the script itself, so the test covers what the upload contains.
"""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from heattwin3d.cli import main as cli_main  # noqa: E402
from test_lod2 import citygml  # noqa: E402


@pytest.fixture
def tileset_dir(tmp_path):
    """A small LoD2 tileset written by `heattwin3d lod2`, as produced before an ion upload."""
    tile = tmp_path / "LoD2_32_553_5348_2_bw"
    tile.mkdir()
    (tile / "LoD2_32_553_5348_1_BW.gml").write_text(citygml(), encoding="utf-8")
    out = tmp_path / "out"
    assert cli_main(["lod2", "--gml-dir", str(tmp_path), "--out", str(out), "--quiet"]) == 0
    assert (out / "tileset.json").is_file()
    return out


def run_package(tileset_dir: Path, zip_path: Path, *extra: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(ROOT / "tools" / "ion_package.py"),
           str(tileset_dir / "tileset.json"), str(zip_path), *extra]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)


def test_packages_tileset_and_every_referenced_tile(tileset_dir, tmp_path):
    zip_path = tmp_path / "ion.zip"
    proc = run_package(tileset_dir, zip_path)
    assert proc.returncode == 0, proc.stderr
    assert zip_path.is_file()

    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        assert "tileset.json" in names
        packaged = json.loads(zf.read("tileset.json"))

        children = packaged["root"]["children"]
        assert children, "the packaged tileset has no tiles"
        for child in children:
            assert child["content"]["uri"] in names, f"{child['content']['uri']} is referenced but not in the zip"

        # The root region is [west, south, east, north, min height, max height] in radians and metres.
        west, south, east, north, low, high = packaged["root"]["boundingVolume"]["region"]
        assert west < east and south < north and low < high

        # Every property summary carries a usable range.
        properties = packaged["properties"]
        assert properties, "the packaged tileset lost its property summary"
        for key, summary in properties.items():
            assert summary["minimum"] <= summary["maximum"], key
        assert "measured_height_m" in properties

        assert "leaf tiles" in packaged["asset"]["extras"]["ion_package"]

    # The tile content is copied byte for byte, not rewritten.
    with zipfile.ZipFile(zip_path) as zf:
        for child in packaged["root"]["children"]:
            uri = child["content"]["uri"]
            assert zf.read(uri) == (tileset_dir / uri).read_bytes()


def test_radius_that_misses_every_tile_is_refused(tileset_dir, tmp_path):
    zip_path = tmp_path / "far.zip"
    proc = run_package(tileset_dir, zip_path, "--lon", "0", "--lat", "0", "--radius-m", "1")
    assert proc.returncode != 0
    assert "no tile selected" in proc.stderr
    assert not zip_path.exists()


def test_radius_around_the_tileset_keeps_it(tileset_dir, tmp_path):
    with zipfile.ZipFile(run_and_read(tileset_dir, tmp_path / "all.zip")) as zf:
        packaged = json.loads(zf.read("tileset.json"))
    west, south, east, north = packaged["root"]["boundingVolume"]["region"][:4]
    lon = (west + east) / 2 * 180.0 / 3.141592653589793
    lat = (south + north) / 2 * 180.0 / 3.141592653589793

    zip_path = tmp_path / "near.zip"
    proc = run_package(tileset_dir, zip_path, "--lon", str(lon), "--lat", str(lat), "--radius-m", "500")
    assert proc.returncode == 0, proc.stderr
    with zipfile.ZipFile(zip_path) as zf:
        near = json.loads(zf.read("tileset.json"))
    assert len(near["root"]["children"]) == len(packaged["root"]["children"])


def run_and_read(tileset_dir: Path, zip_path: Path) -> Path:
    proc = run_package(tileset_dir, zip_path)
    assert proc.returncode == 0, proc.stderr
    return zip_path
