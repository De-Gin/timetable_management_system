"""SQLAlchemy models for persistent storage."""

from __future__ import annotations

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


# Association table for the many-to-many relationship between subjects and
# classes: one subject can be taught in several classes, and one class can
# have several subjects. Whether Class 4A has Biology is now data, not a
# hard-coded assumption.
subject_class_assignments = db.Table(
    "subject_class_assignments",
    db.Column("subject_id", db.Integer, db.ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True),
    db.Column("class_id", db.Integer, db.ForeignKey("class_groups.id", ondelete="CASCADE"), primary_key=True),
)


class Subject(db.Model):
    """A subject row, keyed by unique name."""

    __tablename__ = "subjects"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    teacher = db.Column(db.String(80), nullable=False)
    lessons_per_week = db.Column(db.Integer, nullable=False)

    class_groups = db.relationship(
        "ClassGroup",
        secondary=subject_class_assignments,
        back_populates="subjects",
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "teacher": self.teacher,
            "lessons_per_week": self.lessons_per_week,
            "class_ids": [c.id for c in self.class_groups],
            "class_names": [c.name for c in self.class_groups],
        }


class ClassGroup(db.Model):
    """A class (a cohort of students that needs its own timetable)."""

    __tablename__ = "class_groups"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)

    subjects = db.relationship(
        "Subject",
        secondary=subject_class_assignments,
        back_populates="class_groups",
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "subject_ids": [s.id for s in self.subjects],
        }


class Settings(db.Model):
    """Singleton row holding the schedule configuration."""

    __tablename__ = "settings"

    id = db.Column(db.Integer, primary_key=True)
    start_time = db.Column(db.String(5), default="08:00", nullable=False)
    period_duration = db.Column(db.Integer, default=45, nullable=False)
    break_duration = db.Column(db.Integer, default=10, nullable=False)
    lunch_period = db.Column(db.Integer, default=3, nullable=False)
    lunch_duration = db.Column(db.Integer, default=60, nullable=False)

    def to_dict(self) -> dict:
        return {
            "start_time": self.start_time,
            "period_duration": self.period_duration,
            "break_duration": self.break_duration,
            "lunch_period": self.lunch_period,
            "lunch_duration": self.lunch_duration,
        }

    @classmethod
    def get_or_create(cls) -> "Settings":
        """Return the singleton settings row, creating it on first access."""
        instance = cls.query.first()
        if instance is None:
            instance = cls()
            db.session.add(instance)
            db.session.commit()
        return instance
