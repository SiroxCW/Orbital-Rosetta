"""The frame of the web server: pages from the built frontend, API under /api."""

import dataclasses
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app, create_app
from backend.api.settings import Settings
from backend.api.tests.conftest import INDEX_HTML, write


def test_the_deployed_object_is_called_app() -> None:
    assert app.title == "Orbital Rosetta"


def test_root_answers_with_the_built_page(client: TestClient) -> None:
    answer = client.get("/")
    assert answer.status_code == 200
    assert answer.text == INDEX_HTML


def test_detail_page_address_answers_with_the_built_page(client: TestClient) -> None:
    answer = client.get("/satellite/61784")
    assert answer.status_code == 200
    assert answer.text == INDEX_HTML
    assert answer.headers["cache-control"] == "no-cache"


def test_built_files_are_served(client: TestClient) -> None:
    answer = client.get("/assets/app.js")
    assert answer.status_code == 200
    assert answer.text == "console.log(1)"


def test_missing_file_is_404_and_not_the_page(client: TestClient) -> None:
    assert client.get("/assets/missing.js").status_code == 404
    assert client.get("/favicon.ico").status_code == 404


def test_files_outside_the_built_folder_are_not_served(dist: Path, client: TestClient) -> None:
    write(dist.parent / "secret.txt", "secret")
    answer = client.get("/%2e%2e/secret.txt")
    assert answer.status_code == 404
    assert "secret" not in answer.text.replace("secret.txt", "")
    assert client.get("/%5c%5c192.0.2.1%5cshare%5cfile").status_code == 404
    assert client.get("/bad%00path").status_code == 404
    index_resp = client.get("/index.html")
    assert index_resp.status_code == 200
    assert index_resp.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_unknown_api_path_answers_with_the_error_shape(client: TestClient, method: str) -> None:
    answer = client.request(method, "/api/no-such-call")
    assert answer.status_code == 404
    assert list(answer.json()) == ["error"]
    assert "/api/no-such-call" in answer.json()["error"]


def test_bare_api_address_is_not_a_page(client: TestClient) -> None:
    answer = client.get("/api")
    assert answer.status_code == 404
    assert "error" in answer.json()


def test_without_a_built_frontend_the_reason_is_stated(settings: Settings, tmp_path: Path) -> None:
    unbuilt = dataclasses.replace(settings, frontend_dist=tmp_path / "nothing")
    answer = TestClient(create_app(unbuilt)).get("/")
    assert answer.status_code == 503
    assert "npm run build" in answer.text
