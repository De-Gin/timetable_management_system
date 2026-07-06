# Timetable Management System

A Flask web application for generating and managing school timetables.

Given a set of subjects, teachers, and lesson frequencies, the app generates
conflict-free weekly timetables for one or more parallel classes, with
configurable schedules (period length, breaks, lunch). Data is persisted in
SQLite via SQLAlchemy, and the same functionality is exposed through both a
browser UI and a JSON REST API.

## Screenshots

**Generated timetables** — three parallel classes (4A, 4B, 4C) with different schedules from the same subject set:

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
- Generate timetables for any number of classes in a single request.
- **REST API** for programmatic access (`/api/subjects`, `/api/classes`, `/api/timetable`).
- Data persisted in **SQLite** through SQLAlchemy.
- Unit tests for the scheduling algorithm with `pytest`.

## Architecture

```
timetable_management_system/
├── app.py             Flask application: web views and REST API
├── scheduler.py       Pure-Python scheduling algorithm (framework-agnostic)
├── models.py          SQLAlchemy ORM models
├── templates/         Jinja2 templates
├── static/            CSS
├── tests/             pytest tests for the scheduler
└── requirements.txt
```

### Design decisions

- **Framework-agnostic core.** `scheduler.py` contains the scheduling
  algorithm and has no Flask or SQLAlchemy imports. It works with plain
  dataclasses, making it trivially unit-testable and reusable from any
  presentation layer.
- **Constraint-aware greedy scheduling.** At each slot, the generator picks
  from subjects with lessons remaining, preferring those not used in the
  previous two slots. If that pool empties, the recency constraint is
  relaxed.
- **Variation between parallel classes.** Two classes that share the same
  subject set should not receive identical schedules. The generator
  alternates between a deterministic "fill the busiest subject first"
  strategy and a randomized one, with random seeds derived from class names
  for reproducibility.
- **Application factory pattern.** `create_app(database_uri)` makes it easy
  to spin up the app against a fresh in-memory database for tests.
- **Dual surface.** Browser routes and `/api/*` JSON endpoints both call the
  same domain logic; the API is not an afterthought.

## Getting Started

### Requirements

- Python 3.10 or higher
- pip

### Installation

```bash
git clone https://github.com/De-Gin/timetable_management_system.git
cd timetable_management_system

python -m venv .venv
source .venv/bin/activate         # on Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

### Run the development server

```bash
python app.py
```

Open <http://127.0.0.1:5000> in your browser. SQLite database file
(`timetable.db`) is created automatically on first launch.

### Run the tests

```bash
pytest
```

## REST API

| Method | Path                         | Description                          |
|--------|------------------------------|--------------------------------------|
| GET    | `/api/subjects`              | List all subjects                    |
| POST   | `/api/subjects`              | Create a subject                     |
| DELETE | `/api/subjects/<id>`         | Delete a subject                     |
| GET    | `/api/classes`               | List all classes                     |
| POST   | `/api/classes`               | Create a class                       |
| GET    | `/api/timetable`             | Generate timetables for all classes  |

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
```

## Possible Improvements

- Authentication and per-user data isolation
- Conflict detection when one teacher is assigned to two classes simultaneously
- Manual drag-and-drop editing of generated cells
- Export to PDF or `.ics` calendar files
- Migration to PostgreSQL for multi-user deployments

## Built With

- [Flask](https://flask.palletsprojects.com/)
- [Flask-SQLAlchemy](https://flask-sqlalchemy.palletsprojects.com/)
- [pytest](https://docs.pytest.org/)
- SQLite (standard library)
