"""Sphere Defense Bug Tracker API.

Run:   uvicorn app.main:app --reload
Docs:  http://127.0.0.1:8000/docs   (interactive, try every endpoint from the browser)

Reading endpoints are public. Writing endpoints (POST, PATCH, DELETE) need the header
    X-API-Key: <key>        (default key: dev-key-123, see app/config.py)
"""
import sqlite3
from pathlib import Path as FilePath
from typing import Annotated, Iterator, Optional

from fastapi import Depends, FastAPI, Path, Query, Request, Response, Security
from fastapi import status as http
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import config, database, workflow
from app.models import (
    Bug, BugCreate, BugList, BugUpdate, Comment, CommentCreate, ErrorResponse, GameArea,
    HistoryEntry, Platform, Priority, Severity, SortField, SortOrder, Stats, Status,
    TransitionRequest,
)

app = FastAPI(
    title="Sphere Defense Bug Tracker API",
    version="1.0.0",
    description=(
        "Report and track bugs found in the Sphere Defense game.\n\n"
        "**Auth:** write requests need the `X-API-Key` header (default `dev-key-123`). "
        "Click **Authorize** to set it for every request on this page.\n\n"
        "**Errors:** every error has the shape `{\"error\": {\"code\", \"message\", \"details\"}}`."
    ),
)

# Documented error responses (shown in /docs).
E401 = {401: {"model": ErrorResponse, "description": "Missing or wrong API key"}}
E404 = {404: {"model": ErrorResponse, "description": "Bug not found"}}
E409 = {409: {"model": ErrorResponse, "description": "Status change not allowed"}}
E422 = {422: {"model": ErrorResponse, "description": "Invalid request data"}}


# ---------------------------------------------------------------- errors

class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: object = None):
        self.status_code, self.code, self.message, self.details = status_code, code, message, details


def error_json(status_code: int, code: str, message: str, details: object = None) -> JSONResponse:
    return JSONResponse(status_code=status_code,
                        content={"error": {"code": code, "message": message, "details": details}})


@app.exception_handler(ApiError)
def handle_api_error(_: Request, exc: ApiError):
    return error_json(exc.status_code, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
def handle_validation_error(_: Request, exc: RequestValidationError):
    details = []
    for err in exc.errors():
        loc = [str(part) for part in err["loc"]]
        details.append({
            "location": loc[0],                         # body, query, path or header
            "field": ".".join(loc[1:]) or None,         # e.g. game_state.player_hp
            "message": err["msg"],
        })
    return error_json(422, "validation_error", "Request validation failed", details)


@app.exception_handler(StarletteHTTPException)
def handle_http_error(_: Request, exc: StarletteHTTPException):
    codes = {404: "not_found", 405: "method_not_allowed"}
    return error_json(exc.status_code, codes.get(exc.status_code, "http_error"), str(exc.detail))


# ---------------------------------------------------------------- dependencies

def get_conn() -> Iterator[sqlite3.Connection]:
    conn = database.connect(config.db_path())
    try:
        yield conn
    finally:
        conn.close()


api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)  # adds the Authorize button


def require_api_key(x_api_key: Optional[str] = Security(api_key_header)):
    if x_api_key is None:
        raise ApiError(401, "missing_api_key", "Send your key in the X-API-Key header")
    if x_api_key != config.api_key():
        raise ApiError(401, "invalid_api_key", "The X-API-Key header is not valid")


def find_bug(conn: sqlite3.Connection, bug_id: int) -> dict:
    bug = database.get_bug(conn, bug_id)
    if bug is None:
        raise ApiError(404, "bug_not_found", f"Bug {bug_id} does not exist")
    return bug


BugId = Annotated[int, Path(gt=0, description="Bug id (positive integer)")]
WRITE = [Depends(require_api_key)]


# ---------------------------------------------------------------- system

@app.get("/health", tags=["system"], summary="Is the API running?")
def health():
    return {"status": "ok"}


# ---------------------------------------------------------------- bugs

@app.post("/bugs", response_model=Bug, status_code=http.HTTP_201_CREATED, tags=["bugs"],
          dependencies=WRITE, responses={**E401, **E422}, summary="Report a new bug")
def create_bug(payload: BugCreate, response: Response, conn=Depends(get_conn)):
    bug = database.create_bug(conn, payload.model_dump(mode="json"))
    response.headers["Location"] = f"/bugs/{bug['id']}"
    return bug


@app.get("/bugs", response_model=BugList, tags=["bugs"], responses=E422,
         summary="List bugs with filters, search, sorting and paging")
def list_bugs(
    status: Optional[Status] = None,
    severity: Optional[Severity] = None,
    priority: Optional[Priority] = None,
    game_area: Optional[GameArea] = None,
    platform: Optional[Platform] = None,
    assignee: Optional[str] = None,
    search: Optional[str] = Query(None, min_length=2, max_length=100, description="Text in title or description"),
    sort: SortField = SortField.CREATED_AT,
    order: SortOrder = SortOrder.DESC,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    conn=Depends(get_conn),
):
    filters = {
        "status": status.value if status else None,
        "severity": severity.value if severity else None,
        "priority": priority.value if priority else None,
        "game_area": game_area.value if game_area else None,
        "platform": platform.value if platform else None,
        "assignee": assignee,
    }
    items, total = database.list_bugs(conn, filters, search, sort.value, order.value, limit, offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/bugs/{bug_id}", response_model=Bug, tags=["bugs"], responses={**E404, **E422},
         summary="Get one bug")
def get_bug(bug_id: BugId, conn=Depends(get_conn)):
    return find_bug(conn, bug_id)


@app.patch("/bugs/{bug_id}", response_model=Bug, tags=["bugs"], dependencies=WRITE,
           responses={**E401, **E404, **E422},
           summary="Change some fields of a bug")
def update_bug(payload: BugUpdate, bug_id: BugId, conn=Depends(get_conn)):
    find_bug(conn, bug_id)
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if not changes:
        raise ApiError(422, "empty_update", "Send at least one field to change")
    return database.update_bug(conn, bug_id, changes)


@app.delete("/bugs/{bug_id}", status_code=http.HTTP_204_NO_CONTENT, tags=["bugs"], dependencies=WRITE,
            responses={**E401, **E404}, summary="Delete a bug and its comments and history")
def delete_bug(bug_id: BugId, conn=Depends(get_conn)):
    if not database.delete_bug(conn, bug_id):
        raise ApiError(404, "bug_not_found", f"Bug {bug_id} does not exist")
    return Response(status_code=http.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- workflow

@app.post("/bugs/{bug_id}/transition", response_model=Bug, tags=["workflow"], dependencies=WRITE,
          responses={**E401, **E404, **E409, **E422}, summary="Move a bug to another status")
def transition(payload: TransitionRequest, bug_id: BugId, conn=Depends(get_conn)):
    bug = find_bug(conn, bug_id)
    current, target = Status(bug["status"]), payload.status

    if not workflow.can_move(current, target):
        allowed = sorted(s.value for s in workflow.allowed_next(current))
        raise ApiError(409, "invalid_transition",
                       f"A bug can't go from '{current.value}' to '{target.value}'",
                       {"from": current.value, "to": target.value, "allowed": allowed})
    if target in workflow.NOTE_REQUIRED and not payload.note:
        raise ApiError(422, "note_required", f"Moving a bug to '{target.value}' needs a note explaining why")

    return database.set_status(conn, bug_id, current.value, target.value, payload.note)


@app.get("/workflow", tags=["workflow"], summary="Which status can follow which")
def workflow_rules():
    """The same rules /transition enforces, so clients (like the web page) can show only valid buttons."""
    order = list(Status)  # keep a stable, readable order
    return {
        "transitions": {
            s.value: [t.value for t in order if t in workflow.allowed_next(s)] for s in order
        },
        "note_required": [s.value for s in order if s in workflow.NOTE_REQUIRED],
    }


@app.get("/bugs/{bug_id}/history",response_model=list[HistoryEntry], tags=["workflow"], responses=E404,
         summary="Every status change of a bug, oldest first")
def history(bug_id: BugId, conn=Depends(get_conn)):
    find_bug(conn, bug_id)
    return database.list_history(conn, bug_id)


# ---------------------------------------------------------------- comments

@app.post("/bugs/{bug_id}/comments", response_model=Comment, status_code=http.HTTP_201_CREATED,
          tags=["comments"], dependencies=WRITE, responses={**E401, **E404, **E422},
          summary="Comment on a bug")
def add_comment(payload: CommentCreate, bug_id: BugId, conn=Depends(get_conn)):
    find_bug(conn, bug_id)
    return database.add_comment(conn, bug_id, payload.author, payload.text)


@app.get("/bugs/{bug_id}/comments", response_model=list[Comment], tags=["comments"], responses=E404,
         summary="Comments on a bug, oldest first")
def list_comments(bug_id: BugId, conn=Depends(get_conn)):
    find_bug(conn, bug_id)
    return database.list_comments(conn, bug_id)


# ---------------------------------------------------------------- web page

STATIC_DIR = FilePath(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def web_page():
    """The bug tracker's web interface. It uses this same API, like any other client."""
    return FileResponse(STATIC_DIR / "index.html")


# ---------------------------------------------------------------- stats

@app.get("/stats", response_model=Stats, tags=["stats"], summary="Bug counts for a dashboard")
def stats(conn=Depends(get_conn)):
    def full(counts: dict, enum) -> dict:
        return {member.value: counts.get(member.value, 0) for member in enum}  # include zeros

    by_status = full(database.count_by(conn, "status"), Status)
    open_statuses = [s.value for s in workflow.OPEN]
    return {
        "total": sum(by_status.values()),
        "open": database.count_open(conn, open_statuses),
        "open_critical": database.count_open(conn, open_statuses, severity=Severity.CRITICAL.value),
        "by_status": by_status,
        "by_severity": full(database.count_by(conn, "severity"), Severity),
        "by_game_area": full(database.count_by(conn, "game_area"), GameArea),
    }
