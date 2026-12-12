from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteError

from . import analysis, audio, compare, search

WEB = Path(__file__).resolve().parents[1] / "extension"
HOST = "127.0.0.1:8791"
ORIGINS = {"http://" + HOST, "chrome-extension://jdianpkomnapeappagpeglmcbkgofade"}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def local_only(req: Request, call_next):
    h = req.headers
    if h.get("host") != HOST or ("origin" in h and h["origin"] not in ORIGINS):
        return JSONResponse({"error": "Niedozwolony adres."}, status_code=403)
    if req.method == "POST":
        # Browsers cannot issue this custom header from an arbitrary website without preflight.
        if h.get("x-reelcheck") != "1" or "transfer-encoding" in h:
            return JSONResponse({"error": "Nieprawidłowe żądanie."}, status_code=403)
        maximum = audio.MAX_BYTES if req.url.path == "/api/transcribe" else 128 * 1024
        length = h.get("content-length", "")
        if (
            not length.isascii()
            or not length.isdigit()
            or len(length) > 9
            or int(length) > maximum
        ):
            return JSONResponse(
                {"error": "Plik lub tekst jest za duży."}, status_code=413
            )
    response = await call_next(req)
    response.headers.update(
        {
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; media-src blob: 'self'",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        }
    )
    return response


@app.exception_handler(StarletteError)
async def error(req, exc):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    return JSONResponse({"error": "Sprawdź długość i format danych."}, status_code=422)


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Segment(Input):
    start: float = Field(ge=0, le=180)
    end: float = Field(ge=0, le=180)
    text: str = Field(max_length=4000)


class Material(Input):
    text: str = Field(min_length=1, max_length=12000)
    context: str = Field(default="", max_length=12000)
    segments: list[Segment] = Field(default_factory=list, max_length=500)


class Search(Input):
    query: str = Field(min_length=2, max_length=100)


class Comparison(Input):
    claim: str = Field(min_length=1, max_length=2000)
    evidence: str = Field(min_length=5, max_length=3500)


@app.get("/api/status")
async def status():
    return {
        "name": "ReelCheck",
        "audio": audio.ready(),
        "model": await compare.available(),
    }


@app.post("/api/transcribe")
async def transcribe(request: Request, language: Literal["pl", "en", "auto"] = "pl"):
    try:
        return await run_in_threadpool(audio.transcribe, await request.body(), language)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.post("/api/analyze")
def analyze(data: Material):
    try:
        return {"items": analysis.analyze(data.text, data.context, data.segments)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/search")
async def find(data: Search):
    return await search.search(data.query)


@app.post("/api/compare")
async def compare_text(data: Comparison):
    try:
        return await compare.compare(data.claim, data.evidence)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/")
@app.get("/{filename}")
async def ui(filename: str = "index.html"):
    if filename not in {
        "index.html",
        "style.css",
        "app.js",
        "bridge.js",
        "logo.svg",
        "sample.webm",
    }:
        raise HTTPException(404, "Nie znaleziono pliku.")
    return FileResponse(WEB / filename)
