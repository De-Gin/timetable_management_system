"""
Core scheduling logic for the timetable management system.

This module is framework-agnostic: no Flask, no database. It works with
plain dataclasses so the algorithm is easy to test in isolation and could
be reused from a CLI, a different web framework, or a desktop GUI.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple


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
    Generates weekly timetables for one or more classes.

    The algorithm is a greedy fill with a short-term repetition constraint:
    at each empty slot, we pick from the subjects that still have lessons
    remaining AND were not used in the immediately previous two slots. If
    that pool is empty (only possible near the end), we relax the recency
    constraint.

    For parallel classes that share the same subject set, we alternate two
    selection strategies (highest-remaining-first vs. random) so that two
    classes do not receive identical schedules. Random seeds are derived
    from class names for reproducibility.
    """

    RECENCY_WINDOW = 2
    HISTORY_LIMIT = 5

    def __init__(self, settings: Optional[ScheduleSettings] = None) -> None:
        self.settings = settings or ScheduleSettings()

    # ---- public API ----------------------------------------------------

    def calculate_periods_per_day(self, subjects: List[Subject]) -> int:
        """How many periods per day are required to fit all weekly lessons."""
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

        Returns a mapping of class_name -> 2D grid indexed as
        [day_index][period_index], where each cell is the formatted
        subject string (or an empty string for unfilled slots).
        """
        if not subjects or not class_names:
            return {}

        periods_per_day = self.calculate_periods_per_day(subjects)
        days = len(self.settings.days)
        timetables: Dict[str, List[List[str]]] = {}

        for index, class_name in enumerate(class_names):
            timetables[class_name] = self._generate_one(
                subjects=subjects,
                periods_per_day=periods_per_day,
                days=days,
                class_name=class_name,
                strategy_index=index,
            )

        return timetables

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
        first_period_after_lunch, _ = self.get_period_time(self.settings.lunch_period)
        lunch_start = datetime.strptime(first_period_after_lunch, "%H:%M") - timedelta(
            minutes=self.settings.lunch_duration
        )
        lunch_end = lunch_start + timedelta(minutes=self.settings.lunch_duration)
        return lunch_start.strftime("%H:%M"), lunch_end.strftime("%H:%M")

    # ---- internals -----------------------------------------------------

    def _generate_one(
        self,
        subjects: List[Subject],
        periods_per_day: int,
        days: int,
        class_name: str,
        strategy_index: int,
    ) -> List[List[str]]:
        rng = random.Random(hash(class_name) + strategy_index)
        timetable = [["" for _ in range(periods_per_day)] for _ in range(days)]
        remaining = {s.name: s.lessons_per_week for s in subjects}
        by_name = {s.name: s for s in subjects}
        recent: List[str] = []

        for day in range(days):
            for period in range(periods_per_day):
                chosen = self._select_subject(remaining, recent, rng, strategy_index)
                if chosen is None:
                    continue
                timetable[day][period] = str(by_name[chosen])
                remaining[chosen] -= 1
                recent.append(chosen)
                if len(recent) > self.HISTORY_LIMIT:
                    recent.pop(0)

        return timetable

    def _select_subject(
        self,
        remaining: Dict[str, int],
        recent: List[str],
        rng: random.Random,
        strategy_index: int,
    ) -> Optional[str]:
        recent_window = recent[-self.RECENCY_WINDOW:]
        candidates = [name for name, count in remaining.items() if count > 0 and name not in recent_window]
        if not candidates:
            candidates = [name for name, count in remaining.items() if count > 0]
        if not candidates:
            return None

        # Alternate strategies between parallel classes for variety.
        if strategy_index % 2 == 0:
            return max(candidates, key=lambda name: remaining[name])
        return rng.choice(candidates)
