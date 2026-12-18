"""Fill the database with sample bugs from Sphere Defense's real development.

Run:  python seed.py        (does nothing if the database already has bugs)
"""
from app import config, database

GAME = {"platform": "web", "build_version": "0.1.0", "reporter": "qa.tester"}

# (bug, status changes to apply after creating it)
SAMPLES = [
    ({
        "title": "Everything renders magenta in the Web build",
        "description": "Materials are created at runtime, so their shader is stripped from the build.",
        "steps_to_reproduce": ["Build the game for Web", "Open it in the browser", "Start a match"],
        "expected_result": "Ground, barrier, player and enemies show their own colours",
        "actual_result": "Every object is flat magenta with no lighting",
        "severity": "critical", "priority": "high", "game_area": "build", "assignee": "dev.one",
        "game_state": {"time_left_seconds": 151, "player_hp": 29, "barrier_hp": 0, "kills": 9},
    }, [("in_progress", None), ("fixed", "Copy colours from Resources/ShapeMaterial"),
        ("verified", "Checked in Chrome"), ("closed", None)]),

    ({
        "title": "Console error: class 'SphereCollider' doesn't exist",
        "steps_to_reproduce": ["Build the game for Web", "Open the browser console", "Load the game"],
        "expected_result": "No errors in the console",
        "actual_result": "Can't add component because class 'SphereCollider' doesn't exist (3 errors)",
        "severity": "major", "priority": "high", "game_area": "build", "assignee": "dev.one",
    }, [("in_progress", None), ("fixed", "Added link.xml to keep collider classes"),
        ("verified", None), ("closed", None)]),

    ({
        "title": "Barrier is destroyed in under 30 seconds",
        "description": "Early spawn rate is too high for one player to hold the line.",
        "steps_to_reproduce": ["Start a match", "Defend normally", "Watch barrier HP"],
        "expected_result": "Barrier survives well into the match",
        "actual_result": "Barrier HP hit 0 with 2:31 left",
        "severity": "major", "priority": "high", "game_area": "barrier", "assignee": "dev.two",
        "game_state": {"time_left_seconds": 151, "player_hp": 29, "barrier_hp": 0, "kills": 9},
    }, [("in_progress", None)]),

    ({
        "title": "Obsolete API warning for FindFirstObjectByType",
        "steps_to_reproduce": ["Open the project in Unity 6", "Let scripts compile"],
        "expected_result": "No warnings",
        "actual_result": "Warning: use FindAnyObjectByType instead",
        "severity": "trivial", "priority": "low", "game_area": "other", "platform": "editor",
    }, [("in_progress", None), ("fixed", None), ("verified", None), ("closed", None)]),

    ({
        "title": "Spheres are tiny with the fixed overhead camera",
        "steps_to_reproduce": ["Start a match in a small browser window"],
        "expected_result": "Player and enemies are easy to see",
        "actual_result": "Spheres are a few pixels wide",
        "severity": "minor", "priority": "medium", "game_area": "camera",
    }, [("wont_fix", "Replaced by the over-the-shoulder camera")]),

    ({
        "title": "Enemies leave the barrier to chase the player",
        "steps_to_reproduce": ["Let enemies reach the barrier", "Walk close to them"],
        "expected_result": "Enemies stay on the barrier once they touch it",
        "actual_result": "They break off and chase the player",
        "severity": "major", "priority": "medium", "game_area": "enemies", "assignee": "dev.two",
    }, [("in_progress", None), ("fixed", "Enemies latch onto the barrier")]),

    ({
        "title": "Clicking faster than the fire rate drops shots",
        "description": "Clicks less than 1/12 s apart are ignored instead of queued.",
        "steps_to_reproduce": ["Start a match", "Click the fire button as fast as possible"],
        "expected_result": "Every click fires a shot",
        "actual_result": "Some clicks do nothing",
        "severity": "minor", "priority": "low", "game_area": "weapon",
    }, []),

    ({
        "title": "First click captures the mouse instead of shooting",
        "steps_to_reproduce": ["Load the game", "Click to shoot"],
        "expected_result": "The first click fires",
        "actual_result": "The first click only captures the mouse",
        "severity": "trivial", "priority": "low", "game_area": "ui",
    }, []),
]


def main() -> None:
    conn = database.connect(config.db_path())
    if conn.execute("SELECT COUNT(*) FROM bugs").fetchone()[0]:
        print(f"{config.db_path()} already has bugs, nothing added.")
        return

    for bug, changes in SAMPLES:
        data = {"description": "", "priority": "medium", "assignee": None, "game_state": None, **GAME, **bug}
        created = database.create_bug(conn, data)
        current = "new"
        for status, note in changes:
            database.set_status(conn, created["id"], current, status, note)
            current = status

    print(f"Added {len(SAMPLES)} sample bugs to {config.db_path()}")


if __name__ == "__main__":
    main()
