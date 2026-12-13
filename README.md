# Timetable Management System

[![Tests](https://github.com/De-Gin/timetable_management_system/actions/workflows/tests.yml/badge.svg)](https://github.com/De-Gin/timetable_management_system/actions/workflows/tests.yml)

A Flask web app that generates conflict-free weekly school timetables with a
constraint solver.

You enter subjects, teachers, lessons per week and which classes take each
subject. The app then builds a valid schedule for every class at once, so no
teacher is ever in two classrooms at the same time and no subject runs twice
in a row. Data is stored in SQLite for development or PostgreSQL in production
through SQLAlchemy, and everything is available through a browser UI, a JSON
REST API and iCalendar downloads.

## Screenshots

**Generated timetables:** three parallel classes with different schedules and a per-class iCal download.

![Timetable view](docs/screenshot-timetable.png)

**Subjects management:**

![Subjects page](docs/screenshot-subjects.png)

**Landing page:**

![Index page](docs/screenshot-index.png)

## Features

- Add, edit and remove **subjects** (name, teacher, lessons per week).
- Manage **classes**, each with its own weekly schedule.
- **Per-class subject assignment:** choose which classes take each subject,
  so 4A can have no Physics while 12C has no P.E.
- Schedule settings: start time, period length, break length, and lunch
  position and length.
- **Constraint-solver scheduling** with Google OR-Tools' CP-SAT. The rules
  are hard constraints, not best effort:
  - each subject appears exactly the requested number of times per class;
  - no teacher is in two classrooms at once;
  - no subject repeats in consecutive periods;
  - impossible inputs return a clear error instead of a broken schedule.
- **Reproducible output:** the same input always gives the same timetable.
- **REST API** (`/api/subjects`, `/api/classes`, `/api/timetable`).
- **iCalendar (`.ics`) export** for Google Calendar, Apple Calendar or Outlook.
- **Docker** setup with `docker-compose.yml` that starts the app and PostgreSQL.
- **Automated tests** on every push with GitHub Actions on Python 3.10, 3.11 and 3.12.

## Architecture

```
timetable_management_system/
├── app.py             Flask application: web views and REST API
├── scheduler.py       CP-SAT constraint solver (no Flask imports)
├── ics_export.py      iCalendar (RFC 5545) export
├── models.py          SQLAlchemy models
├── templates/         Jinja2 templates
├── static/            CSS
├── tests/             pytest tests for the scheduler
├── Dockerfile
├── docker-compose.yml
└── .github/workflows/tests.yml
```

### Design decisions

- **Constraint programming instead of a greedy fill.** The first version
  filled slots greedily. It usually worked, but nothing stopped two classes
  from booking the same teacher at the same time. Modelling the problem for
  CP-SAT guarantees every rule holds, and the solver says clearly when no
  valid schedule exists.
- **Scheduler separate from the web layer.** `scheduler.py` and
  `ics_export.py` don't import Flask or SQLAlchemy. They work on plain
  dataclasses, which makes them easy to unit test and to reuse elsewhere.
- **Application factory.** `create_app(database_uri)` creates isolated
  in-memory instances for tests and reads `DATABASE_URL` for Docker.
- **One logic layer for UI and API.** The browser pages and the `/api/*`
  endpoints call the same functions.

### Constraint model

A boolean variable `x[c, d, p, s]` is 1 when class `c` has subject `s` on
day `d` in period `p`. The solver finds an assignment that satisfies:

| # | Constraint |
|---|------------|
| 1 | Each subject appears exactly `lessons_per_week` times per class per week |
| 2 | At most one subject per (class, day, period) |
| 3 | At most one class per (teacher, day, period): no teacher in two places at once |
| 4 | A class never has the same subject in periods `p` and `p+1` on the same day |

For school-sized inputs (5 to 8 subjects, 3 to 5 classes) it solves in well
under a second.

## Getting Started

### Option A: Local Python

Requires Python 3.10 or newer.

```bash
git clone https://github.com/De-Gin/timetable_management_system.git
cd timetable_management_system

python -m venv .venv
source .venv/bin/activate         # on Windows: .venv\Scripts\activate
pip install -r requirements.txt

python app.py                     # set FLASK_DEBUG=1 for debug mode
```

Open <http://127.0.0.1:5000>. A SQLite database is created on first launch.

### Option B: Docker

Requires Docker and Docker Compose.

```bash
docker compose up --build
```

This starts the Flask app and a PostgreSQL 16 container on a shared Docker
network. The app is available at <http://127.0.0.1:5000>.

### Run the tests

```bash
pytest
```

## REST API

| Method | Path | Description |
|--------|------|-------------|
| GET    | `/api/subjects` | List all subjects |
| POST   | `/api/subjects` | Create a subject (optional `class_ids` assigns it to classes) |
| DELETE | `/api/subjects/<id>` | Delete a subject |
| GET    | `/api/classes` | List all classes |
| POST   | `/api/classes` | Create a class |
| GET    | `/api/timetable` | Generate timetables for all classes |
| GET    | `/timetable/<name>.ics` | Download a class's schedule as an iCal file |

### Example

```bash
# Create a class (returns its id, e.g. 1)
curl -X POST http://127.0.0.1:5000/api/classes \
     -H "Content-Type: application/json" \
     -d '{"name": "4A"}'

# Create a subject and assign it to that class
curl -X POST http://127.0.0.1:5000/api/subjects \
     -H "Content-Type: application/json" \
     -d '{"name": "Mathematics", "teacher": "Mr. Smith", "lessons_per_week": 5, "class_ids": [1]}'

# Generate timetables
curl http://127.0.0.1:5000/api/timetable

# Download 4A's schedule as iCalendar
curl -O http://127.0.0.1:5000/timetable/4A.ics
```

## Possible Improvements

- Authentication and per-user data
- Room constraints (each subject needs a suitable room)
- Teacher availability (for example, no Monday lessons for one teacher)
- Weighted soft constraints (prefer Math in the morning)
- Timetables for a full semester
- Alembic migrations

## Built With

- [Flask](https://flask.palletsprojects.com/): web framework
- [Flask-SQLAlchemy](https://flask-sqlalchemy.palletsprojects.com/): ORM
- [Google OR-Tools (CP-SAT)](https://developers.google.com/optimization/cp/cp_solver): constraint solver
- [icalendar](https://icalendar.readthedocs.io/): iCalendar export
- [pytest](https://docs.pytest.org/): testing
- [gunicorn](https://gunicorn.org/): production server
- PostgreSQL and SQLite
