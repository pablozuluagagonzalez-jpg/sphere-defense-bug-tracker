# Sphere Defense Bug Tracker API

A bug tracker for my browser game, Sphere Defense. You can use it to report, edit and delete bugs, from a web page or through the API.

**About me:** I'm a QA tester with 5.5 years of experience in game QA. I made this project to learn API testing and test automation.

**How it was built:** I built it with the help of Claude, an AI assistant, which wrote the code and the tests. My part was the idea, the game's requirements, running the builds, and reporting the problems I found. I'm now using the project to learn how the code and the tests work.

**What I practised with it:**
- Running the server and the tests from PowerShell
- Sending requests and checking status codes in Postman and the browser's Network tab
- Breaking a message on purpose, reading the failed test, and restoring it
- Committing changes to GitHub

**Tools:** Python, FastAPI, SQLite, pytest (168 automated tests), Postman

## 1. Install Python (once)

Install **Python 3.12 or newer** from [python.org/downloads](https://www.python.org/downloads/). On the first screen of the installer, tick **"Add python.exe to PATH"**.

Or install it from PowerShell:

```powershell
winget install Python.Python.3.13
```

Close and reopen PowerShell afterwards, then check it worked:

```powershell
py --version
```

## 2. Set up the project (once)

Run these from the project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`.venv` is a *virtual environment*: a private copy of Python for this project, so its packages don't mix with anything else on your PC.

## 3. Run the API

```powershell
.\.venv\Scripts\python.exe seed.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

`seed.py` adds 8 real bugs from the game's development. Then open:

- **http://127.0.0.1:8000/** for the bug tracker's web interface: a list with filters, search and sorting, a details panel with workflow buttons, history and comments, and forms to report and edit bugs. It's just another client of the API, so every click is an HTTP request you can watch in the browser's DevTools (F12) on the **Network** tab.
- **http://127.0.0.1:8000/docs** for interactive documentation where you can send requests from the browser. Click **Authorize** and enter `dev-key-123` to unlock the write endpoints.
- **http://127.0.0.1:8000/redoc** for the same documentation in a reading layout.

Press `Ctrl+C` to stop the server. `--reload` restarts it automatically when you edit the code.

## 4. Run the tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Useful options:

| Command | What it does |
|---|---|
| `... -m pytest -v` | List every test by name |
| `... -m pytest tests/test_workflow.py` | Run one file |
| `... -m pytest -k title` | Run tests whose name contains "title" |
| `... -m pytest -x` | Stop at the first failure |

Each test runs against its own empty temporary database, so the tests never touch your real `bugs.db`.

## 5. Test with Postman

1. In Postman, click **Import** and choose `postman/SphereDefense-BugTracker.postman_collection.json`.
2. Start the API (step 3).
3. Send requests one by one, or right-click the collection and choose **Run collection** to run all 30 requests and their checks in order.

The collection sends the API key automatically. You can change it, or the server address, in the collection's **Variables** tab. The **Create bug** request saves the new bug's id in `bugId`, and the requests after it use that id.

## Endpoints

| Method | Path | Key needed | What it does |
|---|---|---|---|
| GET | `/health` | | Check the API is up |
| POST | `/bugs` | ✔ | Report a bug → **201** with a `Location` header |
| GET | `/bugs` | | List bugs (filters, search, sort, paging) |
| GET | `/bugs/{id}` | | Get one bug |
| PATCH | `/bugs/{id}` | ✔ | Change some fields |
| DELETE | `/bugs/{id}` | ✔ | Delete a bug → **204** |
| POST | `/bugs/{id}/transition` | ✔ | Change status (follows the workflow) |
| GET | `/bugs/{id}/history` | | Every status change |
| POST | `/bugs/{id}/comments` | ✔ | Add a comment |
| GET | `/bugs/{id}/comments` | | List comments |
| GET | `/stats` | | Counts by status, severity and game area |
| GET | `/workflow` | | Which status can follow which (used by the web page) |

**List options:** `status`, `severity`, `priority`, `game_area`, `platform`, `assignee`, `search` (2+ characters, matched in the title or description), `sort` (`created_at`, `updated_at`, `severity`, `priority`, `title`), `order` (`asc`, `desc`), `limit` (1–100, default 20), `offset`.

Example: `GET /bugs?severity=critical&status=new&sort=priority&order=desc&limit=5`

## Business rules

- **Authentication:** POST, PATCH and DELETE need the `X-API-Key` header. A missing or wrong key returns **401**.
- **Severity vs priority:** *severity* is how bad the bug is (`critical`, `major`, `minor`, `trivial`). *Priority* is how soon it should be fixed (`high`, `medium`, `low`).
- **Game snapshot:** `game_state` must respect the game's limits: player HP 0–30, barrier HP 0–150, time left 0–180 seconds, and at most 150 enemies alive.
- **Changing status:** status can't be changed with PATCH. Use `/transition`, which only allows these moves:

  | From | Can move to |
  |---|---|
  | new | in_progress, wont_fix |
  | in_progress | fixed, wont_fix |
  | fixed | verified, reopened |
  | verified | closed, reopened |
  | closed | reopened |
  | reopened | in_progress, wont_fix |
  | wont_fix | reopened |

  Any other move returns **409**, and the error lists the allowed moves. Moving to `reopened` or `wont_fix` requires a `note` explaining why.

## Errors

Every error has the same shape:

```json
{
  "error": {
    "code": "invalid_transition",
    "message": "A bug can't go from 'new' to 'closed'",
    "details": {"from": "new", "to": "closed", "allowed": ["in_progress", "wont_fix"]}
  }
}
```

| Status | When |
|---|---|
| 401 | Missing or wrong API key (`missing_api_key`, `invalid_api_key`) |
| 404 | Bug or route doesn't exist (`bug_not_found`, `not_found`) |
| 409 | Status change not allowed (`invalid_transition`) |
| 422 | Invalid data (`validation_error`, `empty_update`, `note_required`) |

## Trying it from PowerShell

```powershell
$headers = @{ "X-API-Key" = "dev-key-123" }
$bug = @{
  title = "Enemies walk through the barrier"
  steps_to_reproduce = @("Start a match", "Wait for a big wave")
  expected_result = "Enemies stop at the barrier"
  actual_result = "Two enemies reached the hole"
  severity = "critical"; game_area = "barrier"
  build_version = "0.1.0"; reporter = "qa.tester"
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/bugs -Headers $headers -Body $bug -ContentType "application/json"
Invoke-RestMethod http://127.0.0.1:8000/bugs?severity=critical
```

## Project layout

```
app/
  main.py      endpoints, auth and error handling
  models.py    request/response shapes and validation rules
  workflow.py  allowed status changes
  database.py  SQLite storage (plain SQL)
  config.py    settings from environment variables
  static/      the web interface (index.html, app.js, styles.css)
tests/         pytest suite (one file per feature)
seed.py        sample data
```
