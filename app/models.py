"""Request and response shapes (Pydantic models).

FastAPI uses these to validate incoming JSON and to build the docs at /docs.
Every rule here (lengths, ranges, allowed values) is something a QA analyst can test.
"""
from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


# ---------------------------------------------------------------- allowed values

class Severity(str, Enum):
    """How bad the bug is for the player."""
    CRITICAL = "critical"   # crash, game unplayable, data loss
    MAJOR = "major"         # a core mechanic is broken
    MINOR = "minor"         # wrong but there's a workaround
    TRIVIAL = "trivial"     # cosmetic, typo, warning


class Priority(str, Enum):
    """How soon the team should fix it (a business decision, separate from severity)."""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Status(str, Enum):
    NEW = "new"
    IN_PROGRESS = "in_progress"
    FIXED = "fixed"
    VERIFIED = "verified"
    CLOSED = "closed"
    REOPENED = "reopened"
    WONT_FIX = "wont_fix"


class GameArea(str, Enum):
    """Which part of Sphere Defense the bug is in."""
    PLAYER = "player"
    ENEMIES = "enemies"
    BARRIER = "barrier"
    WEAPON = "weapon"
    CAMERA = "camera"
    ARENA = "arena"
    SPAWNING = "spawning"
    UI = "ui"
    PERFORMANCE = "performance"
    BUILD = "build"
    OTHER = "other"


class Platform(str, Enum):
    WEB = "web"
    EDITOR = "editor"
    WINDOWS = "windows"


class SortField(str, Enum):
    CREATED_AT = "created_at"
    UPDATED_AT = "updated_at"
    SEVERITY = "severity"
    PRIORITY = "priority"
    TITLE = "title"


class SortOrder(str, Enum):
    ASC = "asc"
    DESC = "desc"


# ---------------------------------------------------------------- shared pieces

Step = Annotated[str, Field(min_length=1, max_length=300)]
Name = Annotated[str, Field(min_length=2, max_length=50)]
VERSION_PATTERN = r"^\d+\.\d+\.\d+$"  # e.g. 0.1.0


class GameState(BaseModel):
    """Snapshot of the match when the bug happened. Limits follow the game's rules."""
    model_config = ConfigDict(extra="forbid")

    time_left_seconds: Optional[float] = Field(None, ge=0, le=180, description="0-180 (3-minute match)")
    player_hp: Optional[int] = Field(None, ge=0, le=30, description="0-30")
    barrier_hp: Optional[int] = Field(None, ge=0, le=150, description="0-150")
    kills: Optional[int] = Field(None, ge=0)
    enemies_alive: Optional[int] = Field(None, ge=0, le=150, description="The game caps enemies at 150")


# ---------------------------------------------------------------- bugs

class BugCreate(BaseModel):
    """Body for POST /bugs."""
    model_config = ConfigDict(
        extra="forbid",              # unknown fields are rejected, not silently ignored
        str_strip_whitespace=True,   # "  title  " is stored as "title"
        json_schema_extra={
            "example": {
                "title": "Enemies walk through the barrier",
                "description": "Some enemies pass the barrier ring when many crowd at once.",
                "steps_to_reproduce": [
                    "Start a match",
                    "Wait until 0:30 left without shooting",
                    "Watch the north side of the barrier",
                ],
                "expected_result": "Enemies stop at the barrier and damage it",
                "actual_result": "Two enemies slipped through and reached the hole",
                "severity": "critical",
                "priority": "high",
                "game_area": "barrier",
                "platform": "web",
                "build_version": "0.1.0",
                "reporter": "qa.tester",
                "game_state": {"time_left_seconds": 28, "player_hp": 30, "barrier_hp": 40,
                               "kills": 12, "enemies_alive": 61},
            }
        },
    )

    title: str = Field(min_length=5, max_length=120)
    description: str = Field("", max_length=2000)
    steps_to_reproduce: list[Step] = Field(min_length=1, max_length=20)
    expected_result: str = Field(min_length=1, max_length=500)
    actual_result: str = Field(min_length=1, max_length=500)
    severity: Severity
    priority: Priority = Priority.MEDIUM
    game_area: GameArea
    platform: Platform = Platform.WEB
    build_version: str = Field(pattern=VERSION_PATTERN, examples=["0.1.0"])
    reporter: Name
    assignee: Optional[Name] = None
    game_state: Optional[GameState] = None


class BugUpdate(BaseModel):
    """Body for PATCH /bugs/{id}. Send only the fields you want to change.
    Status is not editable here; use POST /bugs/{id}/transition."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Optional[str] = Field(None, min_length=5, max_length=120)
    description: Optional[str] = Field(None, max_length=2000)
    steps_to_reproduce: Optional[list[Step]] = Field(None, min_length=1, max_length=20)
    expected_result: Optional[str] = Field(None, min_length=1, max_length=500)
    actual_result: Optional[str] = Field(None, min_length=1, max_length=500)
    severity: Optional[Severity] = None
    priority: Optional[Priority] = None
    game_area: Optional[GameArea] = None
    platform: Optional[Platform] = None
    build_version: Optional[str] = Field(None, pattern=VERSION_PATTERN)
    assignee: Optional[Name] = None
    game_state: Optional[GameState] = None

    @model_validator(mode="after")
    def only_some_fields_can_be_null(self):
        nullable = {"assignee", "game_state"}  # null = unassign / clear the snapshot
        for name in self.model_fields_set:
            if getattr(self, name) is None and name not in nullable:
                raise ValueError(f"'{name}' cannot be null")
        return self


class Bug(BaseModel):
    """A stored bug report, as returned by the API."""
    id: int
    title: str
    description: str
    steps_to_reproduce: list[str]
    expected_result: str
    actual_result: str
    severity: Severity
    priority: Priority
    status: Status
    game_area: GameArea
    platform: Platform
    build_version: str
    reporter: str
    assignee: Optional[str]
    game_state: Optional[GameState]
    created_at: datetime
    updated_at: datetime


class BugList(BaseModel):
    items: list[Bug]
    total: int = Field(description="Bugs matching the filters, before paging")
    limit: int
    offset: int


# ---------------------------------------------------------------- workflow

class TransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Status
    note: Optional[str] = Field(None, max_length=500,
                                description="Required when moving to 'reopened' or 'wont_fix'")


class HistoryEntry(BaseModel):
    from_status: Optional[Status] = Field(description="null for the entry created with the bug")
    to_status: Status
    note: Optional[str]
    changed_at: datetime


# ---------------------------------------------------------------- comments

class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    author: Name
    text: str = Field(min_length=1, max_length=1000)


class Comment(BaseModel):
    id: int
    bug_id: int
    author: str
    text: str
    created_at: datetime


# ---------------------------------------------------------------- stats & errors

class Stats(BaseModel):
    total: int
    open: int = Field(description="Bugs in new, in_progress or reopened")
    open_critical: int
    by_status: dict[str, int]
    by_severity: dict[str, int]
    by_game_area: dict[str, int]


class ErrorBody(BaseModel):
    code: str = Field(examples=["not_found"])
    message: str
    details: Optional[Any] = None


class ErrorResponse(BaseModel):
    """Every error the API returns has this shape."""
    error: ErrorBody
