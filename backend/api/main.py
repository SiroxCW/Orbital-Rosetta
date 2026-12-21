"""The web server: the API under /api and the built frontend for everything else.

Run from the repository root:
    uv run uvicorn backend.api.main:app --reload --port 8010
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

from backend.api import detail
from backend.api.errors import ApiError
from backend.api.runs import Runs, start_shortlist_if_needed
from backend.api.satellites import current_status, on_shortlist, satellites_answer
from backend.api.settings import Settings
from backend.check.checks import schema_problems

ALL_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
logger = logging.getLogger("uvicorn.error")


def error_response(status_code: int, message: str) -> JSONResponse:
    """An error in the shape of contracts/examples/api/error.json."""
    return JSONResponse(status_code=status_code, content={"error": message})


def checked(answer: dict[str, Any], schema_name: str) -> dict[str, Any]:
    """The start page relies on the shape, so no answer leaves without this check."""
    problems = schema_problems(answer, schema_name)
    if problems:
        raise ApiError(500, f"The answer breaks the contract ({schema_name}): {problems[0]}")
    return answer


def build_api_router(settings: Settings, runs: Runs) -> APIRouter:
    router = APIRouter(prefix="/api")

    def status_of(norad: int) -> dict[str, Any]:
        return checked(current_status(settings, runs, norad), "status.schema.json")

    def shortlist_norad(norad: str) -> int:
        # norad is taken as text: a number FastAPI cannot read would be answered
        # in FastAPI's own error shape instead of the contract's.
        return on_shortlist(settings, norad)

    def start(norad: int, mode: str) -> JSONResponse:
        started = runs.start(norad, mode)
        if started is None:
            # A run is already active. No second one is started.
            return JSONResponse(status_of(norad), status_code=200)
        return JSONResponse(checked(started, "status.schema.json"), status_code=202)

    # The calls of contracts/README.md, section 5.
    @router.get("/satellites")
    def list_satellites() -> dict[str, Any]:
        return checked(satellites_answer(settings, runs), "api_satellites.schema.json")

    @router.get("/satellites/{norad}/status")
    def satellite_status(norad: int = Depends(shortlist_norad)) -> dict[str, Any]:
        return status_of(norad)

    @router.post("/satellites/{norad}/check")
    def start_check(norad: int = Depends(shortlist_norad)) -> JSONResponse:
        return start(norad, "check")

    @router.post("/satellites/{norad}/decode")
    def start_decode(norad: int = Depends(shortlist_norad)) -> JSONResponse:
        return start(norad, "decode")

    # For the detail view only. Not a contract: see detail.py.
    # `source` is the result the reader picked: "pipeline" or "reference".
    @router.get("/satellites/{norad}/detail")
    def satellite_detail(norad: int = Depends(shortlist_norad), source: str | None = None) -> dict[str, Any]:
        return detail.detail_answer(settings, runs, norad, source)

    @router.get("/satellites/{norad}/decoded")
    def satellite_decoded(norad: int = Depends(shortlist_norad), source: str | None = None) -> dict[str, Any]:
        return detail.decoded_answer(settings, runs, norad, source)

    @router.get("/satellites/{norad}/orbit")
    def satellite_orbit(norad: int = Depends(shortlist_norad)) -> dict[str, Any]:
        return detail.orbit_answer(settings, norad)

    @router.get("/satellites/{norad}/frames/{row}")
    def satellite_frame(row: str, norad: int = Depends(shortlist_norad)) -> dict[str, Any]:
        return detail.frame_answer(settings, norad, row)

    @router.get("/satellites/{norad}/log")
    def satellite_log(norad: int = Depends(shortlist_norad), source: str | None = None) -> dict[str, Any]:
        return detail.text_answer(settings, runs, norad, "log.md", source)

    @router.get("/satellites/{norad}/run-log")
    def satellite_run_log(norad: int = Depends(shortlist_norad)) -> dict[str, Any]:
        return detail.run_log_answer(settings, norad)

    @router.get("/satellites/{norad}/examples")
    def satellite_examples(norad: int = Depends(shortlist_norad)) -> dict[str, Any]:
        return detail.examples_answer(settings, norad)

    @router.get("/satellites/{norad}/report")
    def satellite_report(norad: int = Depends(shortlist_norad), source: str | None = None) -> dict[str, Any]:
        return detail.text_answer(settings, runs, norad, "report.md", source)

    @router.get("/satellites/{norad}/decoder")
    def satellite_decoder(norad: int = Depends(shortlist_norad), source: str | None = None) -> FileResponse:
        return FileResponse(
            detail.decoder_file(settings, runs, norad, source),
            media_type="text/plain; charset=utf-8",
            filename=f"decoder-{norad}.ksy",
        )

    # Must stay the last route of this router. Without it an unknown API path
    # would fall through to the frontend and answer with a page.
    @router.api_route("", methods=ALL_METHODS, include_in_schema=False)
    @router.api_route("/{path:path}", methods=ALL_METHODS, include_in_schema=False)
    def unknown_api_path(request: Request) -> JSONResponse:
        return error_response(404, f"There is no API call {request.method} {request.url.path}.")

    return router


def frontend_response(dist: Path, path: str) -> Response:
    index = dist / "index.html"
    if not index.is_file():
        return PlainTextResponse(
            f"The frontend is not built: {index} does not exist. "
            "Run: cd frontend && npm install && npm run build",
            status_code=503,
        )
    if "\x00" in path or "\\" in path:
        return PlainTextResponse(f"/{path} does not exist.", status_code=404)
    rel = Path(path)
    if rel.is_absolute() or rel.drive:
        return PlainTextResponse(f"/{path} does not exist.", status_code=404)
    try:
        dist_resolved = dist.resolve()
        wanted = (dist_resolved / rel).resolve()
        is_asset = wanted.is_relative_to(dist_resolved) and wanted.is_file()
    except (OSError, ValueError):
        return PlainTextResponse(f"/{path} does not exist.", status_code=404)
    if is_asset:
        headers = {"Cache-Control": "no-cache"} if wanted == index.resolve() else None
        return FileResponse(wanted, headers=headers)
    if "." in path.rsplit("/", 1)[-1]:
        return PlainTextResponse(f"/{path} does not exist.", status_code=404)
    # Pages like /satellite/61784 exist only inside the frontend, which reads
    # the address itself. The page must not be cached, or a new deployment
    # stays invisible until the cache runs out.
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.load()
    runs = Runs(settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Here and not at import, so that importing this module starts nothing.
        start_shortlist_if_needed(settings)
        yield

    app = FastAPI(title="Orbital Rosetta", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.runs = runs
    # The decoded table of a satellite is several megabytes of repeating text.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.include_router(build_api_router(settings, runs))

    @app.exception_handler(ApiError)
    def api_error(_request: Request, error: ApiError) -> JSONResponse:
        return error_response(error.status_code, error.message)

    @app.exception_handler(Exception)
    def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        # The server logs the full error. The answer keeps the contract's shape.
        logger.exception("Unhandled error in %s %s", request.method, request.url.path)
        return error_response(500, f"The server failed: {type(error).__name__}: {error}")

    # The folder is looked up on every request, because a deployment swaps it
    # while the server runs.
    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> Response:
        return frontend_response(settings.frontend_dist, path)

    return app


app = create_app()
