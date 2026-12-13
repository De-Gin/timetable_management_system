"""
Core scheduling logic for the timetable management system.

The scheduler is modeled as a Constraint Satisfaction Problem (CSP) and
solved with Google OR-Tools' CP-SAT solver.

Each class has its own set of assigned subjects: Class 4A might study
Math, English, and History while Class 7D studies Math, Biology, and
Physics. The solver produces a schedule per class that respects the
following hard constraints:

  1. Each subject appears exactly ``lessons_per_week`` times in every class
     it is assigned to.
  2. At most one subject per (class, day, period) slot.
  3. A teacher cannot be in two places at once: for any given (day, period),
     across all classes, each teacher can appear at most once.
  4. The same subject may not appear in two consecutive periods within a class.

The module is framework-agnostic (no Flask, no database) so the algorithm
is easy to test in isolation.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from ortools.sat.python import cp_model


class SchedulingError(Exception):
    """Raised when no valid timetable can be produced for the given inputs."""


@dataclass
class Subject:
    """A subject taught a fixed number of times per week."""

    name: str
    teacher: str
    lessons_per_week: int

    def __str__(self) -> str:
        return f"{self.name} ({self.teacher})"


@dataclass
class ScheduleSettings:
    """Configurable parameters that shape the weekly schedule."""

    start_time: str = "08:00"
    period_duration: int = 45          # minutes
    break_duration: int = 10           # minutes between periods
    lunch_period: int = 3              # lunch happens after this many periods
    lunch_duration: int = 60           # minutes
    days: List[str] = field(
        default_factory=lambda: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    )

    @staticmethod
    def is_valid_time(time_str: str) -> bool:
        try:
            datetime.strptime(time_str, "%H:%M")
            return True
        except ValueError:
            return False


class TimetableGenerator:
    """
    Generates weekly timetables for one or more classes using CP-SAT.

    A boolean variable ``x[c, d, p, s] = 1`` iff class ``c`` has subject
    ``s`` scheduled on day ``d`` in period ``p``. Variables are only
    created for (class, subject) pairs where the subject is assigned to
    that class.
    """

    #: Solver time budget in seconds. Practical schedules solve in well under
    #: a second; this is a safety cap for pathological inputs.
    SOLVER_TIME_LIMIT_SECONDS = 10.0

    def __init__(self, settings: Optional[ScheduleSettings] = None) -> None:
        self.settings = settings or ScheduleSettings()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def calculate_periods_per_day(
        self, subjects_by_class: Dict[str, List[Subject]]
    ) -> int:
        """
        How many periods per day are needed to fit the busiest class.

        Classes with fewer lessons will have empty slots at the end of some
        days; that's expected and represents free time for that cohort.
        """
        if not subjects_by_class:
            return 0
        max_lessons = max(
            (sum(s.lessons_per_week for s in subjects) for subjects in subjects_by_class.values()),
            default=0,
        )
        if max_lessons == 0:
            return 0
        return math.ceil(max_lessons / len(self.settings.days))

    def generate(
        self,
        subjects_by_class: Dict[str, List[Subject]],
    ) -> Dict[str, List[List[str]]]:
        """
        Build a timetable for each class based on its assigned subjects.

        Args:
            subjects_by_class: mapping of ``class_name -> list of subjects``
                assigned to that class.

        Returns:
            A mapping ``class_name -> schedule`` where each schedule is a
            2D grid ``[day_index][period_index]``. Cells are the formatted
            subject string (or an empty string for a free slot).

        Raises:
            SchedulingError: if no feasible schedule exists (typically
                caused by teacher conflicts that cannot be resolved).
        """
        # Drop classes with no subjects, they don't need a timetable.
        subjects_by_class = {
            c: subs for c, subs in subjects_by_class.items() if subs
        }
        if not subjects_by_class:
            return {}

        periods_per_day = self.calculate_periods_per_day(subjects_by_class)
        days_count = len(self.settings.days)

        model, variables = self._build_model(
            subjects_by_class=subjects_by_class,
            days_count=days_count,
            periods_per_day=periods_per_day,
        )

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.SOLVER_TIME_LIMIT_SECONDS
        solver.parameters.random_seed = 42
        # One worker: CP-SAT's parallel search is not deterministic, even with a fixed seed.
        solver.parameters.num_workers = 1
        status = solver.Solve(model)

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise SchedulingError(
                "No valid timetable exists for the current subjects and classes. "
                "This usually means a teacher is over-committed: the same teacher "
                "cannot be in two classrooms at once."
            )

        return self._extract_solution(
            solver=solver,
            variables=variables,
            subjects_by_class=subjects_by_class,
            days_count=days_count,
            periods_per_day=periods_per_day,
        )

    def get_period_time(self, period_index: int) -> Tuple[str, str]:
        """Start and end clock-time for a single period (0-indexed)."""
        try:
            start = datetime.strptime(self.settings.start_time, "%H:%M")
        except ValueError:
            start = datetime.strptime("08:00", "%H:%M")

        offset = period_index * (self.settings.period_duration + self.settings.break_duration)
        if period_index >= self.settings.lunch_period:
            offset += self.settings.lunch_duration - self.settings.break_duration

        period_start = start + timedelta(minutes=offset)
        period_end = period_start + timedelta(minutes=self.settings.period_duration)
        return period_start.strftime("%H:%M"), period_end.strftime("%H:%M")

    def get_lunch_time(self) -> Tuple[str, str]:
        """Start and end clock-time for the lunch break."""
        first_after_lunch, _ = self.get_period_time(self.settings.lunch_period)
        lunch_start = datetime.strptime(first_after_lunch, "%H:%M") - timedelta(
            minutes=self.settings.lunch_duration
        )
        lunch_end = lunch_start + timedelta(minutes=self.settings.lunch_duration)
        return lunch_start.strftime("%H:%M"), lunch_end.strftime("%H:%M")

    # ------------------------------------------------------------------
    # Model construction
    # ------------------------------------------------------------------

    def _build_model(
        self,
        subjects_by_class: Dict[str, List[Subject]],
        days_count: int,
        periods_per_day: int,
    ) -> Tuple[cp_model.CpModel, dict]:
        model = cp_model.CpModel()

        # Decision variables: x[c][d][p][subject_name] ∈ {0, 1}.
        # Only created for subjects actually assigned to the class.
        x: dict = {}
        for class_name, class_subjects in subjects_by_class.items():
            x[class_name] = {}
            names = [s.name for s in class_subjects]
            for d in range(days_count):
                x[class_name][d] = {}
                for p in range(periods_per_day):
                    x[class_name][d][p] = {
                        s: model.NewBoolVar(f"x_{class_name}_{d}_{p}_{s}") for s in names
                    }

        # (1) At most one subject in each (class, day, period) slot.
        for class_name, class_subjects in subjects_by_class.items():
            names = [s.name for s in class_subjects]
            for d in range(days_count):
                for p in range(periods_per_day):
                    model.Add(sum(x[class_name][d][p][s] for s in names) <= 1)

        # (2) Exact weekly lesson counts per class per assigned subject.
        for class_name, class_subjects in subjects_by_class.items():
            for subject in class_subjects:
                total = sum(
                    x[class_name][d][p][subject.name]
                    for d in range(days_count)
                    for p in range(periods_per_day)
                )
                model.Add(total == subject.lessons_per_week)

        # (3) No teacher in two places at once.
        # Build a mapping: teacher -> list of (class_name, subject_name) tuples.
        teacher_slots: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
        for class_name, class_subjects in subjects_by_class.items():
            for subject in class_subjects:
                teacher_slots[subject.teacher].append((class_name, subject.name))

        for teacher, slots in teacher_slots.items():
            if len(slots) < 2:
                continue  # single assignment can never conflict with itself
            for d in range(days_count):
                for p in range(periods_per_day):
                    model.Add(sum(x[c][d][p][s] for c, s in slots) <= 1)

        # (4) No same subject in two consecutive periods within a class.
        for class_name, class_subjects in subjects_by_class.items():
            names = [s.name for s in class_subjects]
            for d in range(days_count):
                for p in range(periods_per_day - 1):
                    for s in names:
                        model.Add(x[class_name][d][p][s] + x[class_name][d][p + 1][s] <= 1)

        return model, x

    def _extract_solution(
        self,
        solver: cp_model.CpSolver,
        variables: dict,
        subjects_by_class: Dict[str, List[Subject]],
        days_count: int,
        periods_per_day: int,
    ) -> Dict[str, List[List[str]]]:
        timetables: Dict[str, List[List[str]]] = {}
        for class_name, class_subjects in subjects_by_class.items():
            by_name = {s.name: s for s in class_subjects}
            schedule = [["" for _ in range(periods_per_day)] for _ in range(days_count)]
            for d in range(days_count):
                for p in range(periods_per_day):
                    for name in by_name:
                        if solver.Value(variables[class_name][d][p][name]) == 1:
                            schedule[d][p] = str(by_name[name])
                            break
            timetables[class_name] = schedule
        return timetables
