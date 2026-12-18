"""Every API test works on its own copy of contracts/examples/."""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.api.settings import REPO_ROOT, Settings

EXAMPLES = REPO_ROOT / "contracts" / "examples"
INDEX_HTML = "<!doctype html><title>test page</title>"


def write(path: Path, text: str) -> None:
    # newline: Python on Windows would write "\r\n", the contract allows only "\n".
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    folder = tmp_path / "dist"
    write(folder / "index.html", INDEX_HTML)
    write(folder / "assets" / "app.js", "console.log(1)")
    return folder


@pytest.fixture
def settings(tmp_path: Path, dist: Path) -> Settings:
    """The example satellites 99999 (with all files) and 99998 (with nothing)."""
    copy = tmp_path / "examples"
    shutil.copytree(EXAMPLES, copy)
    return Settings(
        satellites_file=copy / "satellites.json",
        data_dir=copy / "data",
        results_dir=copy / "results",
        frontend_dist=dist,
        command_package="backend.api.tests.commands",
    )


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))
