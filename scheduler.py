"""
Core scheduling logic for the timetable management system.

The scheduler is modeled as a Constraint Satisfaction Problem (CSP) and
solved with Google OR-Tools' CP-SAT solver. This gives us hard guarantees
that the constraints below are respected, or a clear "infeasible" signal
if no valid schedule exists.

Constraints modeled:
  1. Each subject appears exactly ``lessons_per_week`` times per class per week.
  2. At most one subject per (class, day, period) slot.
  3. A teacher cannot be in two places at once: for any given (day, period),
     across all classes, each teacher can appear at most once.
  4. The same subject may not appear in two consecutive periods within a class.

The module is framework-agnostic (no Flask, no database) so the algorithm
is easy to test in isolation and could be reused from a CLI or a different
web framework.
"""

from __future__ import annotations

import math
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
    ``s`` scheduled on day ``d`` in period ``p``. The solver searches for
    an assignment of these variables that satisfies all the constraints
    described in the module docstring.
    """

    #: Solver time budget in seconds. Practical schedules solve in well under
    #: a second; this is a safety cap for pathological inputs.
    SOLVER_TIME_LIMIT_SECONDS = 10.0

    def __init__(self, settings: Optional[ScheduleSettings] = None) -> None:
        self.settings = settings or ScheduleSettings()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def calculate_periods_per_day(self, subjects: List[Subject]) -> int:
        """How many periods per day are needed to fit all weekly lessons."""
        if not subjects:
            return 0
        total = sum(s.lessons_per_week for s in subjects)
        return math.ceil(total / len(self.settings.days))

    def generate(
        self,
        subjects: List[Subject],
        class_names: List[str],
    ) -> Dict[str, List[List[str]]]:
        """
        Build a timetable for each class.

        Returns a mapping ``class_name -> schedule`` where each schedule is
        a 2D grid indexed as ``[day_index][period_index]`` and each cell is
        the formatted subject string (or an empty string for a free slot).

        Raises:
            SchedulingError: if no feasible schedule exists for the inputs
                (typically caused by teacher conflicts that cannot be
                resolved, e.g. one teacher owning more lessons than the
                total slots available).
        """
        if not subjects or not class_names:
            return {}

        periods_per_day = self.calculate_periods_per_day(subjects)
        days_count = len(self.settings.days)

        model, variables = self._build_model(
            subjects=subjects,
            class_names=class_names,
            days_count=days_count,
            periods_per_day=periods_per_day,
        )

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.SOLVER_TIME_LIMIT_SECONDS
        solver.parameters.random_seed = 42  # reproducible output
        status = solver.Solve(model)

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            raise SchedulingError(
                "No valid timetable exists for the current subjects and classes. "
                "This usually means a teacher is over-committed — the same teacher "
                "cannot be in two classrooms at once."
            )

        return self._extract_solution(
            solver=solver,
            variables=variables,
            subjects=subjects,
            class_names=class_names,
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
        subjects: List[Subject],
        class_names: List[str],
        days_count: int,
        periods_per_day: int,
    ) -> Tuple[cp_model.CpModel, dict]:
        model = cp_model.CpModel()

        subject_names = [s.name for s in subjects]
        lessons = {s.name: s.lessons_per_week for s in subjects}
        teachers = {s.name: s.teacher for s in subjects}

        # Decision variables: x[c][d][p][s] ∈ {0, 1}.
        x: dict = {}
        for c in class_names:
            x[c] = {}
            for d in range(days_count):
                x[c][d] = {}
                for p in range(periods_per_day):
                    x[c][d][p] = {
                        s: model.NewBoolVar(f"x_{c}_{d}_{p}_{s}") for s in subject_names
                    }

        # (1) At most one subject in each (class, day, period).
        for c in class_names:
            for d in range(days_count):
                for p in range(periods_per_day):
                    model.Add(sum(x[c][d][p][s] for s in subject_names) <= 1)

        # (2) Exact weekly lesson counts per class per subject.
        for c in class_names:
            for s in subject_names:
                total = sum(
                    x[c][d][p][s]
                    for d in range(days_count)
                    for p in range(periods_per_day)
                )
                model.Add(total == lessons[s])

        # (3) No teacher in two places at once.
        unique_teachers = sorted(set(teachers.values()))
        for teacher in unique_teachers:
            subjects_for_teacher = [s for s, t in teachers.items() if t == teacher]
            for d in range(days_count):
                for p in range(periods_per_day):
                    model.Add(
                        sum(
                            x[c][d][p][s]
                            for c in class_names
                            for s in subjects_for_teacher
                        )
                        <= 1
                    )

        # (4) No same subject in two consecutive periods (within a day).
        for c in class_names:
            for d in range(days_count):
                for p in range(periods_per_day - 1):
                    for s in subject_names:
                        model.Add(x[c][d][p][s] + x[c][d][p + 1][s] <= 1)

        return model, x

    def _extract_solution(
        self,
        solver: cp_model.CpSolver,
        variables: dict,
        subjects: List[Subject],
        class_names: List[str],
        days_count: int,
        periods_per_day: int,
    ) -> Dict[str, List[List[str]]]:
        subject_by_name = {s.name: s for s in subjects}
        subject_names = [s.name for s in subjects]

        timetables: Dict[str, List[List[str]]] = {}
        for c in class_names:
            schedule = [["" for _ in range(periods_per_day)] for _ in range(days_count)]
            for d in range(days_count):
                for p in range(periods_per_day):
                    for s in subject_names:
                        if solver.Value(variables[c][d][p][s]) == 1:
                            schedule[d][p] = str(subject_by_name[s])
                            break
            timetables[c] = schedule
        return timetables
