#!/usr/bin/env python3
"""
Unit tests for invitation_manager.py and CRM invitation tracking.
"""

import os
import tempfile
import duckdb
import pytest

from invitation_manager import (
    parse_relative_time_days,
    init_sent_invitations_csv,
    init_withdrawn_invitations_csv,
    record_sent_invite_csv,
    record_withdrawn_invite_csv,
    auto_connect_with_hiring_author
)
from crm_db import (
    init_db_schema,
    upsert_person,
    is_connected_or_invited,
    record_invitation_sent,
    record_invitation_withdrawn
)


# ---------------------------------------------------------------------------
# Test Relative Time Parsing
# ---------------------------------------------------------------------------

def test_parse_relative_time_days():
    # Days
    assert parse_relative_time_days("Sent 1 day ago") == 1
    assert parse_relative_time_days("Sent 5 days ago") == 5
    assert parse_relative_time_days("3 days ago") == 3

    # Weeks
    assert parse_relative_time_days("Sent 1 week ago") == 7
    assert parse_relative_time_days("Sent 2 weeks ago") == 14
    assert parse_relative_time_days("Sent 3 weeks ago") == 21
    assert parse_relative_time_days("Sent 4 weeks ago") == 28

    # Months
    assert parse_relative_time_days("Sent 1 month ago") == 30
    assert parse_relative_time_days("Sent 2 months ago") == 60
    assert parse_relative_time_days("3 months ago") == 90

    # Years
    assert parse_relative_time_days("Sent 1 year ago") == 365

    # Edge cases
    assert parse_relative_time_days("Yesterday") == 1
    assert parse_relative_time_days("Today") == 0
    assert parse_relative_time_days("2 hours ago") == 0
    assert parse_relative_time_days("just now") == 0
    assert parse_relative_time_days("") == -1
    assert parse_relative_time_days("Random invalid string") == -1


# ---------------------------------------------------------------------------
# Test CSV Persistence
# ---------------------------------------------------------------------------

def test_sent_and_withdrawn_csv_persistence(tmp_path, monkeypatch):
    test_sent_csv = str(tmp_path / "test_sent.csv")
    test_withdrawn_csv = str(tmp_path / "test_withdrawn.csv")

    monkeypatch.setattr("invitation_manager.SENT_INVITATIONS_CSV", test_sent_csv)
    monkeypatch.setattr("invitation_manager.WITHDRAWN_INVITATIONS_CSV", test_withdrawn_csv)

    # 1. Sent invite recording
    record_sent_invite_csv(
        name="Rohit Sharma",
        profile_url="https://www.linkedin.com/in/rohit-sharma-recruiter/",
        context_url="https://www.linkedin.com/feed/update/urn:li:activity:123/",
        note_sent=False
    )
    assert os.path.exists(test_sent_csv)
    with open(test_sent_csv, "r", encoding="utf-8") as f:
        content = f.read()
        assert "Rohit Sharma" in content
        assert "rohit-sharma-recruiter" in content
        assert "SENT" in content

    # 2. Withdrawn invite recording
    record_withdrawn_invite_csv(
        name="Vikram Singh",
        headline="Talent Acquisition Lead",
        profile_url="https://www.linkedin.com/in/vikram-singh/",
        days_pending=25
    )
    assert os.path.exists(test_withdrawn_csv)
    with open(test_withdrawn_csv, "r", encoding="utf-8") as f:
        w_content = f.read()
        assert "Vikram Singh" in w_content
        assert "25" in w_content
        assert "WITHDRAWN" in w_content


# ---------------------------------------------------------------------------
# Test DuckDB CRM Invitation Integration
# ---------------------------------------------------------------------------

@pytest.fixture
def temp_duckdb():
    fd, path = tempfile.mkstemp(suffix=".duckdb")
    os.close(fd)
    if os.path.exists(path):
        os.remove(path)
    from crm_db import get_db_connection
    con = get_db_connection(path)
    yield con, path
    con.close()
    if os.path.exists(path):
        os.remove(path)


def test_crm_is_connected_or_invited(temp_duckdb):
    con, _ = temp_duckdb

    # Insert a 1st degree connection
    upsert_person(
        con=con,
        slug="john-doe-de",
        name="John Doe",
        headline="Senior Data Engineer",
        relationship_status="CONNECTION"
    )

    # Insert a pending invite
    upsert_person(
        con=con,
        slug="priya-recruiter",
        name="Priya Patel",
        headline="Technical Recruiter",
        relationship_status="PENDING_INVITE"
    )

    # Insert a general person
    upsert_person(
        con=con,
        slug="random-person",
        name="Random Person",
        headline="Student",
        relationship_status="GENERAL"
    )

    assert is_connected_or_invited("john-doe-de", con=con) is True
    assert is_connected_or_invited("John Doe", con=con) is True
    assert is_connected_or_invited("priya-recruiter", con=con) is True
    assert is_connected_or_invited("Priya Patel", con=con) is True

    assert is_connected_or_invited("random-person", con=con) is False
    assert is_connected_or_invited("unknown-slug", con=con) is False


def test_crm_record_invitation_sent_and_withdrawn(temp_duckdb):
    con, _ = temp_duckdb

    # Send invitation
    slug = "ananya-tech-recruiter"
    name = "Ananya Roy"
    ok = record_invitation_sent(
        slug=slug,
        name=name,
        headline="Lead TA at BigCorp",
        profile_url=f"https://www.linkedin.com/in/{slug}/",
        context_url="https://www.linkedin.com/posts/xyz",
        con=con
    )
    assert ok is True

    # Verify status in DB
    row = con.execute("SELECT relationship_status, category, priority_score FROM people WHERE slug = ?", [slug]).fetchone()
    assert row[0] == "PENDING_INVITE"
    assert row[1] == "RECRUITER"
    assert row[2] == 90

    # Verify interaction logged
    act_row = con.execute("SELECT interaction_type, person_slug FROM interactions WHERE person_slug = ?", [slug]).fetchone()
    assert act_row[0] == "SENT_INVITE"

    # Withdraw invitation
    withdrawn = record_invitation_withdrawn(slug, con=con)
    assert withdrawn is True

    # Verify status updated
    row_updated = con.execute("SELECT relationship_status FROM people WHERE slug = ?", [slug]).fetchone()
    assert row_updated[0] == "WITHDRAWN"

    # Verify withdrawal interaction logged
    w_act = con.execute("SELECT interaction_type FROM interactions WHERE person_slug = ? AND interaction_type = 'WITHDREW_INVITE'", [slug]).fetchone()
    assert w_act is not None


def test_auto_connect_daily_cap_check():
    # If current_connects >= max_connects, it should stop and return daily_cap_reached
    lead = {
        "author": "Tech Recruiter",
        "profile_url": "https://www.linkedin.com/in/test-recruiter/"
    }
    success, reason = auto_connect_with_hiring_author(
        driver=None,
        lead=lead,
        current_connects=10,
        max_connects=10
    )
    assert success is False
    assert reason == "daily_cap_reached"


def test_auto_connect_no_profile_url():
    lead = {
        "author": "Anonymous Poster",
        "profile_url": ""
    }
    success, reason = auto_connect_with_hiring_author(
        driver=None,
        lead=lead,
        current_connects=0,
        max_connects=10
    )
    assert success is False
    assert reason == "no_profile_url"


def test_count_invitations_sent_this_week(tmp_path, monkeypatch):
    from datetime import datetime, timedelta
    from invitation_manager import count_invitations_sent_this_week

    test_csv = str(tmp_path / "test_sent_weekly.csv")
    monkeypatch.setattr("invitation_manager.SENT_INVITATIONS_CSV", test_csv)

    now = datetime.now()
    d1 = (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    d3 = (now - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")
    d10 = (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")

    with open(test_csv, "w", newline="", encoding="utf-8") as f:
        f.write("Timestamp,Name,Profile URL,Context URL,Note Sent,Status\n")
        f.write(f"{d1},Recruiter One,https://linkedin.com/in/r1/,,No,SENT\n")
        f.write(f"{d3},Recruiter Two,https://linkedin.com/in/r2/,,No,SENT\n")
        f.write(f"{d10},Recruiter Old,https://linkedin.com/in/r-old/,,No,SENT\n")

    count = count_invitations_sent_this_week()
    assert count == 2


def test_run_connection_campaign_weekly_budget_reached(monkeypatch):
    from invitation_manager import run_connection_campaign
    from unittest.mock import MagicMock

    mock_driver = MagicMock()
    monkeypatch.setattr("invitation_manager.count_invitations_sent_today", lambda: 5)
    monkeypatch.setattr("invitation_manager.count_invitations_sent_this_week", lambda: 125)

    sent = run_connection_campaign(mock_driver, max_daily=20, max_weekly=120)
    assert sent == 0
    mock_driver.get.assert_not_called()
