"""Tests for the framework-agnostic scheduling logic."""

import pytest

from scheduler import ScheduleSettings, Subject, TimetableGenerator


@pytest.fixture
def basic_subjects():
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


def test_empty_inputs_return_empty_dict(generator):
    assert generator.generate([], ["4A"]) == {}
    assert generator.generate([Subject("Math", "Mr. Smith", 5)], []) == {}


def test_periods_per_day_rounds_up(generator, basic_subjects):
    # 5 + 4 + 3 + 3 = 15 lessons across 5 days → 3 periods per day
    assert generator.calculate_periods_per_day(basic_subjects) == 3


def test_periods_per_day_handles_uneven_distribution(generator):
    subjects = [Subject("Math", "Mr. Smith", 7)]  # 7 lessons / 5 days → 2
    assert generator.calculate_periods_per_day(subjects) == 2


def test_generate_produces_one_timetable_per_class(generator, basic_subjects):
    timetables = generator.generate(basic_subjects, ["4A", "4B", "4C"])
    assert set(timetables.keys()) == {"4A", "4B", "4C"}


def test_each_subject_appears_the_correct_number_of_times(generator, basic_subjects):
    timetables = generator.generate(basic_subjects, ["4A"])
    schedule = timetables["4A"]
    flat = [cell for day in schedule for cell in day if cell]

    counts = {s.name: 0 for s in basic_subjects}
    for cell in flat:
        for s in basic_subjects:
            if cell.startswith(s.name):
                counts[s.name] += 1
                break

    for s in basic_subjects:
        assert counts[s.name] == s.lessons_per_week, (
            f"Expected {s.lessons_per_week} lessons of {s.name}, got {counts[s.name]}"
        )


def test_avoids_immediate_repetition_when_possible(generator, basic_subjects):
    """A subject should not appear in the immediately previous slot when other
    options exist. We don't enforce this hard — the algorithm falls back if
    no candidates remain — but in this scenario there are always options."""
    timetables = generator.generate(basic_subjects, ["4A"])
    schedule = timetables["4A"]
    flat = [cell for day in schedule for cell in day if cell]
    for i in range(1, len(flat)):
        assert flat[i] != flat[i - 1], f"Found repeat at position {i}: {flat[i]}"


def test_parallel_classes_have_different_schedules(generator, basic_subjects):
    timetables = generator.generate(basic_subjects, ["4A", "4B"])
    assert timetables["4A"] != timetables["4B"]


def test_same_class_name_produces_reproducible_output(basic_subjects):
    gen_a = TimetableGenerator(ScheduleSettings())
    gen_b = TimetableGenerator(ScheduleSettings())
    assert gen_a.generate(basic_subjects, ["4A"]) == gen_b.generate(basic_subjects, ["4A"])


def test_period_times_progress_correctly(generator):
    """Periods before lunch should be back-to-back with break_duration gaps."""
    start1, end1 = generator.get_period_time(0)
    start2, _ = generator.get_period_time(1)
    assert start1 == "08:00"
    assert end1 == "08:45"
    assert start2 == "08:55"  # 8:45 + 10 minute break


def test_lunch_break_offsets_following_periods(generator):
    """Period after lunch should start after the full lunch duration."""
    # Periods are 45 + 10 = 55 mins apart before lunch.
    # Lunch happens after period index `lunch_period` = 3 (0-indexed).
    # So period 0, 1, 2 are before lunch.
    # Period 3 (the 4th) is the first after lunch.
    _, end_of_period_2 = generator.get_period_time(2)
    start_of_period_3, _ = generator.get_period_time(3)
    # Difference should be lunch_duration (60), not break_duration (10)
    assert end_of_period_2 == "10:35"
    assert start_of_period_3 == "11:35"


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
