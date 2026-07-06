"""Tests for the framework-agnostic scheduling logic."""

import pytest

from scheduler import ScheduleSettings, SchedulingError, Subject, TimetableGenerator


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def basic_subjects():
    """A well-formed subject set — each teacher owns one subject."""
    return [
        Subject("Math", "Mr. Smith", 5),
        Subject("English", "Mrs. Jones", 4),
        Subject("History", "Mr. Brown", 3),
        Subject("Physics", "Dr. Lee", 3),
    ]


@pytest.fixture
def generator():
    return TimetableGenerator(ScheduleSettings(
        start_time="08:00",
        period_duration=45,
        break_duration=10,
        lunch_period=3,
        lunch_duration=60,
    ))


def _flatten(schedule):
    """Flatten a 2D schedule into a linear list of filled cells."""
    return [cell for day in schedule for cell in day if cell]


def _subject_name(cell):
    """Extract the subject name from a rendered cell like 'Math (Mr. Smith)'."""
    return cell.split(" (")[0]


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_empty_inputs_return_empty_dict(generator):
    assert generator.generate([], ["4A"]) == {}
    assert generator.generate([Subject("Math", "Mr. Smith", 5)], []) == {}


def test_periods_per_day_rounds_up(generator, basic_subjects):
    # 5 + 4 + 3 + 3 = 15 lessons across 5 days → 3 periods per day
    assert generator.calculate_periods_per_day(basic_subjects) == 3


def test_periods_per_day_handles_uneven_distribution(generator):
    subjects = [Subject("Math", "Mr. Smith", 7)]  # 7 lessons / 5 days → 2
    assert generator.calculate_periods_per_day(subjects) == 2


# ---------------------------------------------------------------------------
# Solver correctness
# ---------------------------------------------------------------------------


def test_generate_produces_one_timetable_per_class(generator, basic_subjects):
    timetables = generator.generate(basic_subjects, ["4A", "4B", "4C"])
    assert set(timetables.keys()) == {"4A", "4B", "4C"}


def test_lesson_counts_are_exact(generator, basic_subjects):
    """Each subject must appear exactly `lessons_per_week` times per class."""
    timetables = generator.generate(basic_subjects, ["4A", "4B"])
    for class_name, schedule in timetables.items():
        cells = _flatten(schedule)
        counts = {}
        for cell in cells:
            name = _subject_name(cell)
            counts[name] = counts.get(name, 0) + 1
        for subject in basic_subjects:
            assert counts.get(subject.name, 0) == subject.lessons_per_week, (
                f"Class {class_name}: expected {subject.lessons_per_week} "
                f"{subject.name}, got {counts.get(subject.name, 0)}"
            )


def test_no_consecutive_repetition(generator, basic_subjects):
    """CP-SAT enforces this as a hard constraint — no consecutive same subject."""
    timetables = generator.generate(basic_subjects, ["4A", "4B"])
    for schedule in timetables.values():
        for day in schedule:
            for i in range(1, len(day)):
                if day[i] and day[i - 1]:
                    assert _subject_name(day[i]) != _subject_name(day[i - 1]), (
                        f"Consecutive repeat found: {day[i - 1]} then {day[i]}"
                    )


def test_no_teacher_conflict_across_parallel_classes(generator):
    """
    Constraint 3: two classes cannot share a teacher at the same (day, period).
    We use shared teachers to make the constraint non-trivial.
    """
    subjects = [
        Subject("Math", "Ms. Chen", 3),      # Ms. Chen teaches both classes
        Subject("English", "Mr. Doe", 3),    # Mr. Doe teaches both classes
        Subject("History", "Ms. Ali", 2),
    ]
    timetables = generator.generate(subjects, ["4A", "4B"])

    days_count = len(generator.settings.days)
    periods_per_day = generator.calculate_periods_per_day(subjects)

    for d in range(days_count):
        for p in range(periods_per_day):
            teachers_in_slot = []
            for class_name in timetables:
                cell = timetables[class_name][d][p]
                if cell:
                    # Cell format: "Subject (Teacher)"
                    teacher = cell.split(" (")[1].rstrip(")")
                    teachers_in_slot.append(teacher)
            assert len(teachers_in_slot) == len(set(teachers_in_slot)), (
                f"Teacher conflict at day {d}, period {p}: {teachers_in_slot}"
            )


def test_infeasible_input_raises_scheduling_error(generator):
    """
    One teacher, more lessons than a single class can absorb, taught across
    multiple parallel classes → provably infeasible.
    """
    subjects = [
        Subject("Math", "Only Teacher", 5),
        Subject("English", "Only Teacher", 5),
        Subject("Science", "Only Teacher", 5),
    ]
    # 15 lessons / 5 days = 3 periods per day. With 4 parallel classes and
    # only one teacher, we'd need the teacher in 4 places at once every slot.
    with pytest.raises(SchedulingError):
        generator.generate(subjects, ["4A", "4B", "4C", "4D"])


def test_reproducible_output(basic_subjects):
    """Same inputs must produce the same schedule (seed pinned in solver)."""
    gen_a = TimetableGenerator(ScheduleSettings())
    gen_b = TimetableGenerator(ScheduleSettings())
    assert gen_a.generate(basic_subjects, ["4A"]) == gen_b.generate(basic_subjects, ["4A"])


# ---------------------------------------------------------------------------
# Time arithmetic
# ---------------------------------------------------------------------------


def test_period_times_progress_correctly(generator):
    """Periods before lunch should be back-to-back with break_duration gaps."""
    start1, end1 = generator.get_period_time(0)
    start2, _ = generator.get_period_time(1)
    assert start1 == "08:00"
    assert end1 == "08:45"
    assert start2 == "08:55"  # 8:45 + 10 minute break


def test_lunch_break_offsets_following_periods(generator):
    """Period after lunch should start after the full lunch duration."""
    _, end_of_period_2 = generator.get_period_time(2)
    start_of_period_3, _ = generator.get_period_time(3)
    assert end_of_period_2 == "10:35"
    assert start_of_period_3 == "11:35"  # 60-min lunch replaces the 10-min break


def test_lunch_window_matches_settings(generator):
    lunch_start, lunch_end = generator.get_lunch_time()
    # 3 periods × 45 mins + 2 breaks × 10 mins = 155 mins after 08:00 → 10:35
    assert lunch_start == "10:35"
    assert lunch_end == "11:35"


def test_is_valid_time():
    assert ScheduleSettings.is_valid_time("08:00")
    assert ScheduleSettings.is_valid_time("23:59")
    assert not ScheduleSettings.is_valid_time("25:00")
    assert not ScheduleSettings.is_valid_time("8:00 AM")
    assert not ScheduleSettings.is_valid_time("not a time")
