"""The frame of the web server: pages from the built frontend, API under /api."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.main import app, create_app

INDEX_HTML = "<!doctype html><title>test page</title>"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    folder = tmp_path / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (folder / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    return folder


@pytest.fixture
def client(dist: Path) -> TestClient:
    return TestClient(create_app(dist))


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
    (dist.parent / "secret.txt").write_text("secret", encoding="utf-8")
    answer = client.get("/%2e%2e/secret.txt")
    assert answer.status_code == 404
    assert "secret" not in answer.text.replace("secret.txt", "")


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


def test_without_a_built_frontend_the_reason_is_stated(tmp_path: Path) -> None:
    answer = TestClient(create_app(tmp_path / "nothing")).get("/")
    assert answer.status_code == 503
    assert "npm run build" in answer.text
