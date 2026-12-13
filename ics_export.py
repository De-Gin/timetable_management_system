"""
iCalendar (.ics) export for generated timetables.

Produces an RFC 5545 calendar file that can be imported into Google
Calendar, Apple Calendar, Outlook, or any other iCal-compatible client.
Events repeat weekly for a fixed horizon (default: 12 weeks, about one term).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import List

from icalendar import Calendar, Event

from scheduler import TimetableGenerator


def _next_monday(reference: date) -> date:
    """Return the date of the next Monday on or after ``reference``."""
    days_ahead = (0 - reference.weekday()) % 7  # Monday = 0
    if days_ahead == 0 and reference.weekday() != 0:
        days_ahead = 7
    return reference + timedelta(days=days_ahead)


def build_ics(
    class_name: str,
    schedule: List[List[str]],
    generator: TimetableGenerator,
    weeks: int = 12,
    start_from: date | None = None,
) -> bytes:
    """
    Serialize a class schedule as an iCalendar byte string.

    Args:
        class_name: name of the class this calendar belongs to.
        schedule: 2D grid ``[day][period]`` from ``TimetableGenerator.generate``.
        generator: the generator that produced ``schedule`` (used to look up
            period times and day labels).
        weeks: number of weeks to repeat the schedule for.
        start_from: reference date; the calendar starts on the next Monday
            on or after this date. Defaults to today.

    Returns:
        The calendar rendered as iCalendar bytes, ready to serve as a
        ``text/calendar`` HTTP response.
    """
    calendar = Calendar()
    calendar.add("prodid", "-//Timetable Management System//EN")
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", f"{class_name} timetable")

    monday = _next_monday(start_from or date.today())
    days = generator.settings.days

    for week_offset in range(weeks):
        for day_index, _day_name in enumerate(days):
            event_date = monday + timedelta(weeks=week_offset, days=day_index)
            for period_index, cell in enumerate(schedule[day_index]):
                if not cell:
                    continue
                _add_event(
                    calendar=calendar,
                    class_name=class_name,
                    cell=cell,
                    event_date=event_date,
                    period_index=period_index,
                    generator=generator,
                )

    return calendar.to_ical()


def _add_event(
    calendar: Calendar,
    class_name: str,
    cell: str,
    event_date: date,
    period_index: int,
    generator: TimetableGenerator,
) -> None:
    start_str, end_str = generator.get_period_time(period_index)
    start_time = datetime.strptime(start_str, "%H:%M").time()
    end_time = datetime.strptime(end_str, "%H:%M").time()

    event = Event()
    event.add("summary", cell)
    event.add("dtstart", datetime.combine(event_date, start_time))
    event.add("dtend", datetime.combine(event_date, end_time))
    event.add("description", f"Class {class_name}")
    event.add("location", f"Class {class_name}")
    event["uid"] = f"{uuid.uuid4()}@timetable-management-system"

    calendar.add_component(event)
