"""The bug life cycle: which status can follow which.

    new          -> in_progress, wont_fix
    in_progress  -> fixed, wont_fix
    fixed        -> verified, reopened      (QA checks the fix)
    verified     -> closed, reopened
    closed       -> reopened
    reopened     -> in_progress, wont_fix
    wont_fix     -> reopened

Moving to 'reopened' or 'wont_fix' needs a note explaining why.
"""
from app.models import Status

ALLOWED: dict[Status, set[Status]] = {
    Status.NEW: {Status.IN_PROGRESS, Status.WONT_FIX},
    Status.IN_PROGRESS: {Status.FIXED, Status.WONT_FIX},
    Status.FIXED: {Status.VERIFIED, Status.REOPENED},
    Status.VERIFIED: {Status.CLOSED, Status.REOPENED},
    Status.CLOSED: {Status.REOPENED},
    Status.REOPENED: {Status.IN_PROGRESS, Status.WONT_FIX},
    Status.WONT_FIX: {Status.REOPENED},
}

NOTE_REQUIRED: set[Status] = {Status.REOPENED, Status.WONT_FIX}

OPEN: set[Status] = {Status.NEW, Status.IN_PROGRESS, Status.REOPENED}


def allowed_next(current: Status) -> set[Status]:
    return ALLOWED[current]


def can_move(current: Status, target: Status) -> bool:
    return target in ALLOWED[current]
