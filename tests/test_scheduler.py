"""Tests for the framework-agnostic scheduling logic."""

import pytest

from scheduler import ScheduleSettings, SchedulingError, Subject, TimetableGenerator


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def basic_subjects():
    """A shared subject pool used by all classes in most tests."""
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
    assert generator.generate({}) == {}
    assert generator.generate({"4A": []}) == {}


def test_periods_per_day_uses_busiest_class(generator, basic_subjects):
    # 4A has all 15 lessons; 4B has just Math (5). Busiest = 15 → 3 periods.
    subjects_by_class = {
        "4A": basic_subjects,
        "4B": [basic_subjects[0]],
    }
    assert generator.calculate_periods_per_day(subjects_by_class) == 3


# ---------------------------------------------------------------------------
# Solver correctness (shared subject pool — all classes take everything)
# ---------------------------------------------------------------------------


def test_generate_produces_one_timetable_per_class(generator, basic_subjects):
    timetables = generator.generate({
        "4A": basic_subjects,
        "4B": basic_subjects,
        "4C": basic_subjects,
    })
    assert set(timetables.keys()) == {"4A", "4B", "4C"}


def test_lesson_counts_are_exact(generator, basic_subjects):
    """Each subject must appear exactly `lessons_per_week` times in each class."""
    timetables = generator.generate({
        "4A": basic_subjects,
        "4B": basic_subjects,
    })
    for class_name, schedule in timetables.items():
        counts = {}
        for cell in _flatten(schedule):
            name = _subject_name(cell)
            counts[name] = counts.get(name, 0) + 1
        for subject in basic_subjects:
            assert counts.get(subject.name, 0) == subject.lessons_per_week


def test_no_consecutive_repetition(generator, basic_subjects):
    timetables = generator.generate({
        "4A": basic_subjects,
        "4B": basic_subjects,
    })
    for schedule in timetables.values():
        for day in schedule:
            for i in range(1, len(day)):
                if day[i] and day[i - 1]:
                    assert _subject_name(day[i]) != _subject_name(day[i - 1])


def test_no_teacher_conflict_across_parallel_classes(generator):
    """Two classes cannot share a teacher at the same (day, period)."""
    shared_subjects = [
        Subject("Math", "Ms. Chen", 3),
        Subject("English", "Mr. Doe", 3),
        Subject("History", "Ms. Ali", 2),
    ]
    timetables = generator.generate({
        "4A": shared_subjects,
        "4B": shared_subjects,
    })

    days_count = len(generator.settings.days)
    periods_per_day = generator.calculate_periods_per_day({"4A": shared_subjects})

    for d in range(days_count):
        for p in range(periods_per_day):
            teachers_here = []
            for class_name in timetables:
                cell = timetables[class_name][d][p]
                if cell:
                    teacher = cell.split(" (")[1].rstrip(")")
                    teachers_here.append(teacher)
            assert len(teachers_here) == len(set(teachers_here)), (
                f"Teacher conflict at day {d}, period {p}: {teachers_here}"
            )


def test_infeasible_input_raises_scheduling_error(generator):
    subjects = [
        Subject("Math", "Only Teacher", 5),
        Subject("English", "Only Teacher", 5),
        Subject("Science", "Only Teacher", 5),
    ]
    with pytest.raises(SchedulingError):
        generator.generate({
            "4A": subjects,
            "4B": subjects,
            "4C": subjects,
            "4D": subjects,
        })


def test_reproducible_output(basic_subjects):
    gen_a = TimetableGenerator(ScheduleSettings())
    gen_b = TimetableGenerator(ScheduleSettings())
    assert gen_a.generate({"4A": basic_subjects}) == gen_b.generate({"4A": basic_subjects})


# ---------------------------------------------------------------------------
# Per-class subject assignments (the new feature)
# ---------------------------------------------------------------------------


def test_class_only_gets_its_assigned_subjects(generator):
    """
    Class 4A studies Math + English. Class 7D studies Math + Biology.
    Neither class should ever see the other's exclusive subject.
    """
    math = Subject("Math", "Mr. Smith", 3)
    english = Subject("English", "Mrs. Jones", 2)
    biology = Subject("Biology", "Dr. Green", 3)

    timetables = generator.generate({
        "4A": [math, english],
        "7D": [math, biology],
    })

    for cell in _flatten(timetables["4A"]):
        subject_name = _subject_name(cell)
        assert subject_name in {"Math", "English"}, (
            f"4A should not have {subject_name}"
        )
    for cell in _flatten(timetables["7D"]):
        subject_name = _subject_name(cell)
        assert subject_name in {"Math", "Biology"}, (
            f"7D should not have {subject_name}"
        )


def test_shared_teacher_across_classes_with_different_subjects(generator):
    """
    Ms. Chen teaches Math to 4A and Physics to 7D. The solver must never
    schedule both lessons at the same slot.
    """
    math = Subject("Math", "Ms. Chen", 3)
    physics = Subject("Physics", "Ms. Chen", 3)
    english = Subject("English", "Mr. Doe", 3)

    timetables = generator.generate({
        "4A": [math, english],
        "7D": [physics, english],
    })

    days_count = len(generator.settings.days)
    periods_per_day = generator.calculate_periods_per_day({"4A": [math, english]})

    for d in range(days_count):
        for p in range(periods_per_day):
            cells = [timetables[c][d][p] for c in ("4A", "7D")]
            teachers_here = [cell.split(" (")[1].rstrip(")") for cell in cells if cell]
            assert len(teachers_here) == len(set(teachers_here)), (
                f"Teacher conflict at day {d}, period {p}: {teachers_here}"
            )


def test_class_without_subjects_is_dropped(generator, basic_subjects):
    """A class assigned no subjects should not appear in the output."""
    timetables = generator.generate({
        "4A": basic_subjects,
        "4B": [],  # no subjects assigned
    })
    assert "4A" in timetables
    assert "4B" not in timetables


# ---------------------------------------------------------------------------
# Time arithmetic
# ---------------------------------------------------------------------------


def test_period_times_progress_correctly(generator):
    start1, end1 = generator.get_period_time(0)
    start2, _ = generator.get_period_time(1)
    assert start1 == "08:00"
    assert end1 == "08:45"
    assert start2 == "08:55"  # 8:45 + 10 minute break


def test_lunch_break_offsets_following_periods(generator):
    _, end_of_period_2 = generator.get_period_time(2)
    start_of_period_3, _ = generator.get_period_time(3)
    assert end_of_period_2 == "10:35"
    assert start_of_period_3 == "11:35"


def test_lunch_window_matches_settings(generator):
    lunch_start, lunch_end = generator.get_lunch_time()
    assert lunch_start == "10:35"
    assert lunch_end == "11:35"


def test_is_valid_time():
    assert ScheduleSettings.is_valid_time("08:00")
    assert ScheduleSettings.is_valid_time("23:59")
    assert not ScheduleSettings.is_valid_time("25:00")
    assert not ScheduleSettings.is_valid_time("8:00 AM")
    assert not ScheduleSettings.is_valid_time("not a time")
