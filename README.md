# Timetable Management System

[![Tests](https://github.com/De-Gin/timetable_management_system/actions/workflows/tests.yml/badge.svg)](https://github.com/De-Gin/timetable_management_system/actions/workflows/tests.yml)

A Flask web application that generates conflict-free weekly school
timetables using a constraint solver.

Given a set of subjects, teachers, and lesson frequencies, the app produces
a valid schedule for one or more parallel classes — respecting hard
constraints like "no teacher can be in two classrooms at once" and "no
subject repeats in consecutive periods." Data is persisted in SQLite (dev)
or PostgreSQL (production) via SQLAlchemy, and the same functionality is
exposed through a browser UI, a JSON REST API, and iCalendar downloads.

## Screenshots

**Generated timetables** — three parallel classes with different schedules, per-class iCal download:

![Timetable view](docs/screenshot-timetable.png)

**Subjects management:**

![Subjects page](docs/screenshot-subjects.png)

**Landing page:**

![Index page](docs/screenshot-index.png)

## Features

- Add, edit, and remove **subjects** (name, teacher, lessons per week).
- Manage **classes** that each get their own weekly schedule.
- Configurable schedule settings: start time, period duration, break length,
  lunch position and duration.
- **Constraint-solver scheduling** using Google OR-Tools' CP-SAT — hard
  guarantees, not best-effort:
  - each subject appears exactly the requested number of times per class;
  - no teacher is in two classrooms at once;
  - no subject repeats in consecutive periods;
  - infeasible inputs produce a clear error, not a broken schedule.
- **REST API** for programmatic access (`/api/subjects`, `/api/classes`, `/api/timetable`).
- **iCalendar (`.ics`) export** — download any class's schedule and import
  it into Google Calendar, Apple Calendar, or Outlook.
- Data persisted in **SQLite** (dev) or **PostgreSQL** (via `DATABASE_URL`) through SQLAlchemy.
- **Dockerized** with a `docker-compose.yml` that spins up the app + Postgres.
- **Automated tests** on every push via GitHub Actions across Python 3.10–3.12.

## Architecture

```
timetable_management_system/
├── app.py             Flask application: web views and REST API
├── scheduler.py       CP-SAT constraint solver (framework-agnostic)
├── ics_export.py      iCalendar (RFC 5545) serialization
├── models.py          SQLAlchemy ORM models
├── templates/         Jinja2 templates
├── static/            CSS
├── tests/             pytest tests for the scheduler
├── Dockerfile
├── docker-compose.yml
└── .github/workflows/tests.yml
```

### Design decisions

- **Constraint programming over greedy heuristics.** The first version used
  a greedy fill; it worked but couldn't guarantee correctness (nothing
  stopped two classes from booking the same teacher at the same time).
  Modeling the problem as a CSP and delegating to CP-SAT gives us hard
  guarantees for free — and a clear "infeasible" signal when no valid
  schedule exists.
- **Framework-agnostic core.** `scheduler.py` and `ics_export.py` have zero
  Flask/SQLAlchemy imports. They work with plain dataclasses, so the
  algorithm is trivially unit-testable and reusable from a CLI or a
  different framework.
- **Application factory pattern.** `create_app(database_uri)` makes it easy
  to spin up isolated in-memory instances for tests, and reads
  `DATABASE_URL` from the environment for Docker deployments.
- **Dual surface.** Browser routes and `/api/*` JSON endpoints both call the
  same domain logic; the API is not an afterthought.

### Constraint model

A boolean decision variable `x[c, d, p, s]` equals 1 iff class `c` has
subject `s` on day `d` in period `p`. The solver searches for an
assignment satisfying:

| # | Constraint                                                                          |
|---|-------------------------------------------------------------------------------------|
| 1 | Exactly `lessons_per_week` occurrences of each subject per class per week           |
| 2 | At most one subject per (class, day, period)                                        |
| 3 | At most one class per (teacher, day, period) — no teacher in two places at once     |
| 4 | For each class, no same subject in periods `p` and `p+1` on the same day            |

For typical school-sized inputs (5–8 subjects, 3–5 classes) the solver
finishes in well under a second.

## Getting Started

### Option A: Local Python

Requires Python 3.10+.

```bash
git clone https://github.com/De-Gin/timetable_management_system.git
cd timetable_management_system

python -m venv .venv
source .venv/bin/activate         # on Windows: .venv\Scripts\activate
pip install -r requirements.txt

python app.py
```

Open <http://127.0.0.1:5000>. A SQLite database file (`timetable.db`) is
created automatically on first launch.

### Option B: Docker

Requires Docker and Docker Compose.

```bash
docker compose up --build
```

This spins up the Flask app and a Postgres 16 container, connected via an
internal Docker network. The app becomes available at <http://127.0.0.1:5000>.

### Run the tests

```bash
pytest
```

## REST API

| Method | Path                          | Description                                     |
|--------|-------------------------------|-------------------------------------------------|
| GET    | `/api/subjects`               | List all subjects                               |
| POST   | `/api/subjects`               | Create a subject                                |
| DELETE | `/api/subjects/<id>`          | Delete a subject                                |
| GET    | `/api/classes`                | List all classes                                |
| POST   | `/api/classes`                | Create a class                                  |
| GET    | `/api/timetable`              | Generate timetables for all classes             |
| GET    | `/timetable/<name>.ics`       | Download a class's schedule as an iCal file     |

### Example

```bash
# Add a subject
curl -X POST http://127.0.0.1:5000/api/subjects \
     -H "Content-Type: application/json" \
     -d '{"name": "Mathematics", "teacher": "Mr. Smith", "lessons_per_week": 5}'

# Add a class
curl -X POST http://127.0.0.1:5000/api/classes \
     -H "Content-Type: application/json" \
     -d '{"name": "4A"}'

# Generate timetables
curl http://127.0.0.1:5000/api/timetable

# Download 4A's schedule as iCalendar
curl -O http://127.0.0.1:5000/timetable/4A.ics
```

## Possible Improvements

- Authentication and per-user data isolation
- Room/classroom constraints (each subject needs a compatible room)
- Teacher availability windows (Mr. Smith doesn't teach on Mondays)
- Soft constraints with weights (prefer Math in the morning)
- Multi-week timetable generation for full semesters
- Alembic migrations for schema evolution

## Built With

- [Flask](https://flask.palletsprojects.com/) — web framework
- [Flask-SQLAlchemy](https://flask-sqlalchemy.palletsprojects.com/) — ORM
- [Google OR-Tools (CP-SAT)](https://developers.google.com/optimization/cp/cp_solver) — constraint solver
- [icalendar](https://icalendar.readthedocs.io/) — RFC 5545 serialization
- [pytest](https://docs.pytest.org/) — testing
- [gunicorn](https://gunicorn.org/) — production WSGI server
- PostgreSQL / SQLite
