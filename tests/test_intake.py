from datetime import date

import pytest

from rafeeq.intake import parse

TODAY = date(2026, 12, 14)  # a Monday


@pytest.mark.parametrize("text, category", [
    ("I need 3 days of annual leave from 21/12 for a family event", "leave"),
    ("My laptop crashes every time I join a Teams call", "it_support"),
    ("I need access to the GitHub org and Jira", "access"),
    ("We need to buy 4 Figma licenses, quote is 7,200 SAR", "procurement"),
    ("Please reimburse my Careem trips, total SAR 640", "expense"),
    ("The AC in meeting room B is not working", "facilities"),
    ("المكيف في غرفة الاجتماعات خربان", "facilities"),
    ("أبغى إجازة يومين الأسبوع الجاي", "leave"),
    ("Can someone update my job title?", "hr_general"),
])
def test_category(text, category):
    assert parse(text, TODAY).category == category


def test_generic_words_do_not_override_specific_ones():
    # "broken" is an IT-ish word, but "desk lamp" makes this a facilities job
    assert parse("Desk lamp in my office is broken", TODAY).category == "facilities"


def test_leave_dates_and_duration():
    p = parse("I need 3 days of annual leave from 21/12 for a family event", TODAY)
    assert (p.start_date, p.end_date, p.days) == ("2026-12-21", "2026-12-23", 3)


def test_date_range_infers_days():
    p = parse("vacation from 2027-01-04 to 2027-01-08", TODAY)
    assert p.days == 5 and p.end_date == "2027-01-08"


def test_next_week_starts_on_sunday():
    p = parse("annual leave next week, two days", TODAY)
    assert p.start_date == "2026-12-20" and p.days == 2


def test_past_day_month_rolls_to_next_year():
    assert parse("leave on 03/01", TODAY).start_date == "2027-01-03"


@pytest.mark.parametrize("text, amount", [
    ("quote is 7,200 SAR", 7200), ("total SAR 640", 640), ("about 900 riyals", 900), ("المبلغ 1500 ريال", 1500),
])
def test_amounts(text, amount):
    assert parse("purchase " + text, TODAY).amount == amount


@pytest.mark.parametrize("text, priority", [
    ("laptop broken, urgent", "high"), ("عاجل الطابعة خربانة", "high"),
    ("new chair, no rush", "low"), ("new chair please", "normal"),
])
def test_priority(text, priority):
    assert parse(text, TODAY).priority == priority


def test_unknown_request_has_low_confidence():
    assert parse("hello", TODAY).confidence < 0.4
