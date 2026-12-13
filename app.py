"""
Flask application: web UI and JSON REST API.

Run with `python app.py` for development. Use a WSGI server such as
gunicorn or waitress for production deployment.
"""

from __future__ import annotations

import os
from typing import List

from flask import Flask, Response, flash, jsonify, redirect, render_template, request, url_for

from ics_export import build_ics
from models import ClassGroup, Settings as SettingsModel, Subject, db
from scheduler import ScheduleSettings, SchedulingError, Subject as DomainSubject, TimetableGenerator


def create_app(database_uri: str | None = None) -> Flask:
    """Application factory.

    The database URI can be passed explicitly (useful for tests) or via the
    ``DATABASE_URL`` environment variable (useful for Docker/production).
    Falls back to a local SQLite file for development.
    """
    app = Flask(__name__)
    if database_uri is None:
        database_uri = os.environ.get("DATABASE_URL", "sqlite:///timetable.db")
    app.config["SQLALCHEMY_DATABASE_URI"] = database_uri
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")

    db.init_app(app)

    with app.app_context():
        db.create_all()

    _register_routes(app)
    return app


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_generator() -> TimetableGenerator:
    """Build a fresh TimetableGenerator from the persisted settings."""
    persisted = SettingsModel.get_or_create()
    settings = ScheduleSettings(
        start_time=persisted.start_time,
        period_duration=persisted.period_duration,
        break_duration=persisted.break_duration,
        lunch_period=persisted.lunch_period,
        lunch_duration=persisted.lunch_duration,
    )
    return TimetableGenerator(settings)


def _domain_subjects() -> List[DomainSubject]:
    """Convert DB rows to plain domain objects (used by the API endpoint)."""
    return [
        DomainSubject(s.name, s.teacher, s.lessons_per_week)
        for s in Subject.query.order_by(Subject.name).all()
    ]


def _subjects_by_class() -> dict:
    """
    Build a ``class_name -> [DomainSubject]`` mapping from the database.

    Every class row appears in the mapping (even ones with no subjects
    assigned), so the timetable page can tell the difference between "no
    classes yet" and "classes exist but nothing is scheduled".
    """
    result: dict = {}
    for c in ClassGroup.query.order_by(ClassGroup.name).all():
        result[c.name] = [
            DomainSubject(s.name, s.teacher, s.lessons_per_week)
            for s in sorted(c.subjects, key=lambda s: s.name)
        ]
    return result


def _build_view_data(
    generator: TimetableGenerator,
    timetables: dict,
    subjects_by_class: dict,
) -> List[dict]:
    """Pre-shape the timetable into per-class rows the template can render."""
    periods_per_day = generator.calculate_periods_per_day(subjects_by_class)
    day_count = len(generator.settings.days)
    lunch_start, lunch_end = generator.get_lunch_time()
    lunch_after = generator.settings.lunch_period

    classes_view = []
    for class_name, schedule in timetables.items():
        rows = []
        for period_index in range(periods_per_day):
            start, end = generator.get_period_time(period_index)
            rows.append(
                {
                    "type": "period",
                    "number": period_index + 1,
                    "start": start,
                    "end": end,
                    "cells": [schedule[d][period_index] for d in range(day_count)],
                }
            )
            if period_index + 1 == lunch_after:
                rows.append(
                    {
                        "type": "lunch",
                        "start": lunch_start,
                        "end": lunch_end,
                    }
                )
        classes_view.append({"name": class_name, "rows": rows})
    return classes_view


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


def _register_routes(app: Flask) -> None:
    # -- Web views ------------------------------------------------------

    @app.route("/")
    def index():
        return render_template(
            "index.html",
            subject_count=Subject.query.count(),
            class_count=ClassGroup.query.count(),
        )

    @app.route("/subjects", methods=["GET", "POST"])
    def subjects_page():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            teacher = request.form.get("teacher", "").strip()
            try:
                lessons = int(request.form.get("lessons_per_week", "0"))
            except ValueError:
                lessons = 0

            class_ids = request.form.getlist("class_ids", type=int)

            if not name or not teacher or lessons <= 0:
                flash("Name, teacher, and a positive lesson count are required.", "error")
            elif Subject.query.filter_by(name=name).first():
                flash(f"A subject named '{name}' already exists.", "error")
            else:
                subject = Subject(name=name, teacher=teacher, lessons_per_week=lessons)
                if class_ids:
                    subject.class_groups = ClassGroup.query.filter(
                        ClassGroup.id.in_(class_ids)
                    ).all()
                db.session.add(subject)
                db.session.commit()
                flash(f"Added '{name}'.", "success")
            return redirect(url_for("subjects_page"))

        subjects = Subject.query.order_by(Subject.name).all()
        classes = ClassGroup.query.order_by(ClassGroup.name).all()
        return render_template("subjects.html", subjects=subjects, classes=classes)

    @app.route("/subjects/<int:subject_id>/edit", methods=["GET", "POST"])
    def edit_subject(subject_id):
        subject = Subject.query.get_or_404(subject_id)
        classes = ClassGroup.query.order_by(ClassGroup.name).all()

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            teacher = request.form.get("teacher", "").strip()
            try:
                lessons = int(request.form.get("lessons_per_week", "0"))
            except ValueError:
                lessons = 0
            class_ids = request.form.getlist("class_ids", type=int)

            if not name or not teacher or lessons <= 0:
                flash("Name, teacher, and a positive lesson count are required.", "error")
                return redirect(url_for("edit_subject", subject_id=subject_id))

            existing = Subject.query.filter_by(name=name).first()
            if existing and existing.id != subject.id:
                flash(f"A subject named '{name}' already exists.", "error")
                return redirect(url_for("edit_subject", subject_id=subject_id))

            subject.name = name
            subject.teacher = teacher
            subject.lessons_per_week = lessons
            subject.class_groups = ClassGroup.query.filter(
                ClassGroup.id.in_(class_ids)
            ).all() if class_ids else []
            db.session.commit()
            flash(f"Updated '{name}'.", "success")
            return redirect(url_for("subjects_page"))

        assigned_ids = {c.id for c in subject.class_groups}
        return render_template(
            "edit_subject.html",
            subject=subject,
            classes=classes,
            assigned_ids=assigned_ids,
        )

    @app.route("/subjects/<int:subject_id>/delete", methods=["POST"])
    def delete_subject(subject_id):
        subject = Subject.query.get_or_404(subject_id)
        db.session.delete(subject)
        db.session.commit()
        flash(f"Removed '{subject.name}'.", "success")
        return redirect(url_for("subjects_page"))

    @app.route("/classes", methods=["GET", "POST"])
    def classes_page():
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            if not name:
                flash("Class name is required.", "error")
            elif ClassGroup.query.filter_by(name=name).first():
                flash(f"A class named '{name}' already exists.", "error")
            else:
                db.session.add(ClassGroup(name=name))
                db.session.commit()
                flash(f"Added class '{name}'.", "success")
            return redirect(url_for("classes_page"))

        classes = ClassGroup.query.order_by(ClassGroup.name).all()
        return render_template("classes.html", classes=classes)

    @app.route("/classes/<int:class_id>/delete", methods=["POST"])
    def delete_class(class_id):
        class_group = ClassGroup.query.get_or_404(class_id)
        db.session.delete(class_group)
        db.session.commit()
        flash(f"Removed class '{class_group.name}'.", "success")
        return redirect(url_for("classes_page"))

    @app.route("/settings", methods=["GET", "POST"])
    def settings_page():
        settings = SettingsModel.get_or_create()
        if request.method == "POST":
            new_start = request.form.get("start_time", settings.start_time)
            if not ScheduleSettings.is_valid_time(new_start):
                flash("Start time must be in HH:MM format.", "error")
                return redirect(url_for("settings_page"))

            try:
                settings.start_time = new_start
                settings.period_duration = int(request.form["period_duration"])
                settings.break_duration = int(request.form["break_duration"])
                settings.lunch_period = int(request.form["lunch_period"])
                settings.lunch_duration = int(request.form["lunch_duration"])
            except (KeyError, ValueError):
                flash("All durations must be whole numbers.", "error")
                return redirect(url_for("settings_page"))

            db.session.commit()
            flash("Settings saved.", "success")
            return redirect(url_for("settings_page"))

        return render_template("settings.html", settings=settings)

    @app.route("/timetable")
    def timetable_page():
        subjects_by_class = _subjects_by_class()

        if not subjects_by_class:
            return render_template(
                "timetable.html",
                classes_view=None,
                message="Add at least one class first.",
            )

        # Filter out classes with no assigned subjects for a nicer message.
        assigned = {c: subs for c, subs in subjects_by_class.items() if subs}
        if not assigned:
            return render_template(
                "timetable.html",
                classes_view=None,
                message=(
                    "No subjects are assigned to any class yet. "
                    "Go to Subjects and pick which classes each subject belongs to."
                ),
            )

        generator = _build_generator()
        try:
            timetables = generator.generate(assigned)
        except SchedulingError as exc:
            return render_template("timetable.html", classes_view=None, message=str(exc))

        classes_view = _build_view_data(generator, timetables, assigned)
        return render_template(
            "timetable.html",
            classes_view=classes_view,
            days=generator.settings.days,
        )

    @app.route("/timetable/<string:class_name>.ics")
    def timetable_ics(class_name):
        """Download a class's schedule as an iCalendar file."""
        class_group = ClassGroup.query.filter_by(name=class_name).first_or_404()
        if not class_group.subjects:
            return f"Class '{class_name}' has no subjects assigned.", 400

        subjects_by_class = _subjects_by_class()
        assigned = {c: subs for c, subs in subjects_by_class.items() if subs}

        generator = _build_generator()
        try:
            timetables = generator.generate(assigned)
        except SchedulingError as exc:
            return str(exc), 400

        ics_data = build_ics(class_group.name, timetables[class_group.name], generator)
        response = Response(ics_data, content_type="text/calendar; charset=utf-8")
        response.headers["Content-Disposition"] = (
            f'attachment; filename="{class_group.name}_timetable.ics"'
        )
        return response

    # -- REST API -------------------------------------------------------

    @app.route("/api/subjects", methods=["GET", "POST"])
    def api_subjects():
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            name = (data.get("name") or "").strip()
            teacher = (data.get("teacher") or "").strip()
            try:
                lessons = int(data.get("lessons_per_week", 0))
            except (TypeError, ValueError):
                lessons = 0

            if not name or not teacher or lessons <= 0:
                return jsonify({"error": "name, teacher, and positive lessons_per_week are required"}), 400
            if Subject.query.filter_by(name=name).first():
                return jsonify({"error": f"subject '{name}' already exists"}), 409

            subject = Subject(name=name, teacher=teacher, lessons_per_week=lessons)

            class_ids = data.get("class_ids") or []
            if class_ids:
                subject.class_groups = ClassGroup.query.filter(
                    ClassGroup.id.in_(class_ids)
                ).all()

            db.session.add(subject)
            db.session.commit()
            return jsonify(subject.to_dict()), 201

        return jsonify([s.to_dict() for s in Subject.query.order_by(Subject.name).all()])

    @app.route("/api/subjects/<int:subject_id>", methods=["DELETE"])
    def api_delete_subject(subject_id):
        subject = Subject.query.get_or_404(subject_id)
        db.session.delete(subject)
        db.session.commit()
        return "", 204

    @app.route("/api/classes", methods=["GET", "POST"])
    def api_classes():
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            name = (data.get("name") or "").strip()
            if not name:
                return jsonify({"error": "name is required"}), 400
            if ClassGroup.query.filter_by(name=name).first():
                return jsonify({"error": f"class '{name}' already exists"}), 409

            class_group = ClassGroup(name=name)
            db.session.add(class_group)
            db.session.commit()
            return jsonify(class_group.to_dict()), 201

        return jsonify([c.to_dict() for c in ClassGroup.query.order_by(ClassGroup.name).all()])

    @app.route("/api/timetable", methods=["GET"])
    def api_timetable():
        subjects_by_class = _subjects_by_class()
        assigned = {c: subs for c, subs in subjects_by_class.items() if subs}
        if not assigned:
            return jsonify({
                "error": "no subjects are assigned to any class; assign subjects on the /subjects page"
            }), 400
        generator = _build_generator()
        try:
            return jsonify(generator.generate(assigned))
        except SchedulingError as exc:
            return jsonify({"error": str(exc)}), 422


# Module-level app for `flask run` and WSGI servers.
app = create_app()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
