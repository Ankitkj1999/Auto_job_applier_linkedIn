import os
import tempfile
import pytest
from unittest.mock import MagicMock, patch
import duckdb

import crm_db
from network_crm_touch import run_crm_network_touch, recycle_tab, touch_profile
from job_applier import extract_and_record_job_hirer


@pytest.fixture
def temp_crm_db():
    """Creates an isolated temporary DuckDB file for testing."""
    fd, path = tempfile.mkstemp(suffix=".duckdb")
    os.close(fd)
    if os.path.exists(path):
        os.remove(path)
    con = crm_db.get_db_connection(path)
    yield con, path
    con.close()
    if os.path.exists(path):
        os.remove(path)


def test_classify_person():
    # Big Tech Recruiter
    cat, score = crm_db.classify_person("Senior Technical Recruiter", company="Google")
    assert cat == crm_db.TIER_BIG_TECH_RECRUITER
    assert score == 100

    # General Recruiter
    cat, score = crm_db.classify_person("Talent Acquisition Specialist", company="Acme Corp")
    assert cat == crm_db.TIER_RECRUITER
    assert score == 90

    # Domain Authority
    cat, score = crm_db.classify_person("VP of Engineering", company="FinTech")
    assert cat == crm_db.TIER_DOMAIN_AUTHORITY
    assert score == 80

    cat, score = crm_db.classify_person("Head of Data & AI", company="Startup")
    assert cat == crm_db.TIER_DOMAIN_AUTHORITY
    assert score == 80

    # Senior Data Engineer / Architect
    cat, score = crm_db.classify_person("Principal Data Engineer", company="Enterprise")
    assert cat == crm_db.TIER_SENIOR_DE
    assert score == 70

    cat, score = crm_db.classify_person("Enterprise Solutions Architect", company="Cloud Co")
    assert cat == crm_db.TIER_SENIOR_DE
    assert score == 70

    # Pending Invite
    cat, score = crm_db.classify_person("Project Manager", relationship_status="PENDING_INVITE")
    assert cat == crm_db.TIER_PENDING_INVITE
    assert score == 65

    # Job Hirer
    cat, score = crm_db.classify_person("Engineering Manager", relationship_status="JOB_HIRER")
    assert cat == crm_db.TIER_RECRUITER
    assert score == 85

    # Feed Lead
    cat, score = crm_db.classify_person("Product Manager", relationship_status="FEED_LEAD")
    assert cat == crm_db.TIER_RECRUITER
    assert score == 60

    # Peer
    cat, score = crm_db.classify_person("Data Engineer (PySpark, Snowflake)")
    assert cat == crm_db.TIER_PEER
    assert score == 50

    # General
    cat, score = crm_db.classify_person("Civil Engineer")
    assert cat == crm_db.TIER_GENERAL
    assert score == 10


def test_extract_clean_slug():
    assert crm_db.extract_clean_slug("https://www.linkedin.com/in/john-doe-123/") == "john-doe-123"
    assert crm_db.extract_clean_slug("https://linkedin.com/in/jane_doe?trk=public") == "jane_doe"
    assert crm_db.extract_clean_slug("https://example.com/other") == ""
    assert crm_db.extract_clean_slug("") == ""


def test_upsert_and_retrieve_person(temp_crm_db):
    con, path = temp_crm_db

    # Insert new person
    ok = crm_db.upsert_person(
        con=con,
        slug="sundarpichai",
        name="Sundar Pichai",
        headline="CEO at Alphabet and Google",
        company="Google",
        relationship_status="CONNECTION"
    )
    assert ok is True

    row = con.execute("SELECT slug, name, category, priority_score, visit_count FROM people WHERE slug = 'sundarpichai'").fetchone()
    assert row[0] == "sundarpichai"
    assert row[1] == "Sundar Pichai"
    assert row[4] == 0

    # Update with new headline & verify visit count preserved
    con.execute("UPDATE people SET visit_count = 5 WHERE slug = 'sundarpichai'")
    ok2 = crm_db.upsert_person(
        con=con,
        slug="sundarpichai",
        headline="CEO at Alphabet",
    )
    assert ok2 is True

    row2 = con.execute("SELECT headline, visit_count FROM people WHERE slug = 'sundarpichai'").fetchone()
    assert row2[0] == "CEO at Alphabet"
    assert row2[1] == 5


def test_record_visit_and_interactions(temp_crm_db):
    con, path = temp_crm_db

    crm_db.upsert_person(con=con, slug="recruiter-bob", headline="Senior Tech Recruiter", company="Amazon")
    crm_db.record_visit(con=con, slug="recruiter-bob", post_liked=True, context_url="https://linkedin.com/in/recruiter-bob")

    person = con.execute("SELECT visit_count, like_count, last_visited_at FROM people WHERE slug = 'recruiter-bob'").fetchone()
    assert person[0] == 1
    assert person[1] == 1
    assert person[2] is not None

    interaction = con.execute("SELECT person_slug, interaction_type, details FROM interactions WHERE person_slug = 'recruiter-bob'").fetchone()
    assert interaction[0] == "recruiter-bob"
    assert interaction[1] == "VISIT"
    assert "Post Liked: Yes" in interaction[2]


def test_get_profiles_due_for_touch(temp_crm_db):
    con, path = temp_crm_db

    # Person 1: High priority never visited
    crm_db.upsert_person(con=con, slug="recruiter-1", headline="Talent Partner at Google", company="Google")
    # Person 2: Medium priority never visited
    crm_db.upsert_person(con=con, slug="peer-1", headline="Data Engineer", company="Tech")
    # Person 3: High priority visited today (not due)
    crm_db.upsert_person(con=con, slug="recruiter-2", headline="Recruiter", company="Microsoft")
    crm_db.record_visit(con=con, slug="recruiter-2", post_liked=False)

    profiles = crm_db.get_profiles_due_for_touch(con=con, days_interval=14, limit=10)
    slugs = [p["slug"] for p in profiles]

    assert "recruiter-1" in slugs
    assert "peer-1" in slugs
    assert "recruiter-2" not in slugs
    # Higher priority first
    assert slugs.index("recruiter-1") < slugs.index("peer-1")


def test_get_crm_stats(temp_crm_db):
    con, path = temp_crm_db

    crm_db.upsert_person(con=con, slug="p1", headline="Recruiter at Google", company="Google")
    crm_db.upsert_person(con=con, slug="p2", headline="VP of Data", relationship_status="CONNECTION")
    crm_db.upsert_person(con=con, slug="p3", headline="Software Engineer", relationship_status="PENDING_INVITE")
    crm_db.record_visit(con=con, slug="p1")

    stats = crm_db.get_crm_stats(con=con)
    assert stats["total_people"] == 3
    assert stats["total_visited"] == 1
    assert stats["visited_last_14d"] == 1
    assert stats["categories"]["BIG_TECH_RECRUITER"] == 1
    assert stats["categories"]["DOMAIN_AUTHORITY"] == 1
    assert stats["relationships"]["PENDING_INVITE"] == 1


def test_extract_and_record_job_hirer(temp_crm_db):
    con, path = temp_crm_db

    mock_driver = MagicMock()
    mock_container = MagicMock()
    mock_container.is_displayed.return_value = True

    mock_link = MagicMock()
    mock_link.get_attribute.return_value = "https://www.linkedin.com/in/sarah-connor-talent/"
    mock_link.text = "Sarah Connor"
    mock_link.find_elements.return_value = []

    mock_headline = MagicMock()
    mock_headline.text = "Lead Tech Recruiter at SkyNet"

    mock_container.find_elements.side_effect = lambda by, val: (
        [mock_link] if "/in/" in val else ([mock_headline] if "headline" in val or "subtitle" in val else [])
    )
    mock_driver.find_elements.return_value = [mock_container]

    res = extract_and_record_job_hirer(
        mock_driver,
        company="SkyNet",
        job_title="Senior Data Engineer",
        job_url="https://linkedin.com/jobs/view/123",
        con=con
    )

    assert res is not None
    assert res["slug"] == "sarah-connor-talent"
    assert res["name"] == "Sarah Connor"

    row = con.execute("SELECT slug, name, company, relationship_status FROM people WHERE slug = 'sarah-connor-talent'").fetchone()
    assert row is not None
    assert row[0] == "sarah-connor-talent"
    assert row[1] == "Sarah Connor"
    assert row[2] == "SkyNet"
    assert row[3] == "JOB_HIRER"
