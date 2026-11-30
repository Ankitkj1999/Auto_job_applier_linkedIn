import os
import csv
import pytest
from recruiter_lead_miner import (
    extract_emails,
    extract_phone_numbers,
    extract_application_links,
    classify_job_role,
    classify_work_arrangement,
    extract_location_country,
    extract_experience_level,
    extract_key_skills,
    build_recruiter_search_url,
    init_recruiter_leads_csv,
    load_previously_collected_leads,
    record_recruiter_lead,
)


def test_extract_emails():
    text = (
        "We are hiring Senior Data Engineers! Please send your CV to "
        "careers@fintech.co.in or contact hr.lead@globaltech.com. "
        "Do not email support@example.com or image_avatar.png."
    )
    emails = extract_emails(text)
    assert "careers@fintech.co.in" in emails
    assert "hr.lead@globaltech.com" in emails
    assert "support@example.com" not in emails
    assert not any(e.endswith(".png") for e in emails)


def test_extract_phone_numbers():
    text = (
        "Immediate requirement for PySpark Developer! "
        "Drop resume on WhatsApp: +91 98765-43210 or call on 9811223344. "
        "US candidates can contact: +1 (415) 555-0199. "
        "Salary is 3500000 INR, year 2026."
    )
    phones = extract_phone_numbers(text)
    assert len(phones) >= 2
    # Check that +91 98765-43210 and US format are captured
    assert any("98765" in p for p in phones)
    assert any("555" in p for p in phones)
    # Check that salary number 3500000 is not captured as phone
    assert not any("3500000" in p for p in phones)


def test_extract_application_links():
    text = (
        "Apply directly via our form: https://forms.gle/abcXYZ123 or "
        "check ATS at https://jobs.lever.co/company/data-engineer"
    )
    links = extract_application_links(text)
    assert "https://forms.gle/abcXYZ123" in links
    assert "https://jobs.lever.co/company/data-engineer" in links


def test_classify_job_role():
    # Data Engineering
    assert classify_job_role("Hiring Lead Data Engineer with Databricks, PySpark and Snowflake") == "Data Engineering"
    # Data Analyst
    assert classify_job_role("Urgent opening for Power BI & Tableau Data Analyst") == "Data Analyst"
    # Data Scientist
    assert classify_job_role("Looking for Generative AI and Machine Learning Data Scientist") == "Data Scientist"
    # SDE / Backend
    assert classify_job_role("Hiring SDE 2 Backend Engineer with Java Spring Boot") == "SDE / Backend"
    # Full Stack
    assert classify_job_role("Immediate opening: Full Stack Developer (React and Node.js)") == "Full Stack"
    # Mobile
    assert classify_job_role("Flutter and iOS Mobile App Developer wanted") == "Mobile"


def test_classify_work_arrangement():
    assert classify_work_arrangement("100% remote work from home opportunity anywhere in India") == "Remote"
    assert classify_work_arrangement("Hybrid model - 2 days/week in office") == "Hybrid"
    assert classify_work_arrangement("Onsite position in Gurugram, Haryana. Relocate to office.") == "On-site"
    assert classify_work_arrangement("Great salary and benefits package") == "Unspecified"


def test_extract_location_country():
    # Specific Indian Hub
    assert extract_location_country("Opening located in Bengaluru (Hybrid)") == "Bengaluru, India"
    # US Hub
    assert extract_location_country("Role based in Dallas, Texas") == "Dallas, United States"
    # UK Hub
    assert extract_location_country("Fintech client in London, United Kingdom") == "London, United Kingdom"
    # UAE Hub
    assert extract_location_country("Senior Consultant in Dubai (UAE)") == "Dubai, United Arab Emirates"
    # Remote
    assert extract_location_country("Global remote role open to candidates worldwide") == "Remote / Worldwide"


def test_extract_experience_level():
    assert extract_experience_level("Looking for 4-8 years experience in Data Engineering") == "4-8 years"
    assert extract_experience_level("Requirements: 5+ yrs in software design") == "5+ yrs"
    assert extract_experience_level("Campus hiring for fresher entry level graduates") == "Fresher / Entry-Level"
    assert extract_experience_level("High salary role") == "Not Specified"


def test_extract_key_skills():
    text = "We use Python, PySpark, Snowflake, AWS, Databricks, SQL, and Docker daily."
    skills = extract_key_skills(text)
    assert "Python" in skills
    assert "PySpark" in skills
    assert "Snowflake" in skills
    assert "AWS" in skills
    assert "Databricks" in skills
    assert "SQL" in skills


def test_build_recruiter_search_url():
    # 1. Past-month with date_posted
    url_month = build_recruiter_search_url('"data engineer" "email"', freshness="past-month", page=1, sort_by="date_posted")
    assert "datePosted=%22past-month%22" in url_month
    assert "sortBy=%22date_posted%22" in url_month

    # 2. Older / All-time posts (freshness='all' omits datePosted)
    url_all = build_recruiter_search_url('"data engineer" "email"', freshness="all", page=3, sort_by="relevance")
    assert "datePosted" not in url_all
    assert "page=3" in url_all
    assert "sortBy" not in url_all


def test_csv_init_and_lead_recording(tmp_path, monkeypatch):
    test_csv = str(tmp_path / "test_recruiter_leads.csv")
    import recruiter_lead_miner
    monkeypatch.setattr(recruiter_lead_miner, "LEADS_CSV", test_csv)

    # Initial empty load
    initial_seen = recruiter_lead_miner.load_previously_collected_leads()
    assert len(initial_seen) == 0
    assert os.path.exists(test_csv)

    # Record a lead
    lead_data = {
        "author": "Priya Sharma",
        "headline": "Lead Technical Recruiter at BigData Corp",
        "category": "Data Engineering",
        "work_arrangement": "Remote",
        "location": "Bengaluru, India",
        "emails": ["priya.sharma@bigdatacorp.in"],
        "phones": ["+91 99887 76655"],
        "links": ["https://forms.gle/xyz123"],
        "experience": "3-6 years",
        "skills": ["Python", "PySpark", "Snowflake"],
        "query": '"hiring" "data engineer" "email"',
        "snippet": "Hiring Data Engineers with PySpark! Share CV at priya.sharma@bigdatacorp.in or WA +91 99887 76655",
        "post_url": "https://www.linkedin.com/feed/update/urn:li:activity:999111222/",
        "profile_url": "https://www.linkedin.com/in/priyarecruiter/",
        "post_id": "urn:li:activity:999111222"
    }
    recruiter_lead_miner.record_recruiter_lead(lead_data)

    # Verify reload has the post ID and email_role key
    updated_seen = recruiter_lead_miner.load_previously_collected_leads()
    assert "urn:li:activity:999111222" in updated_seen
    assert "priya.sharma@bigdatacorp.in_data engineering" in updated_seen

    # Read CSV row content
    with open(test_csv, "r", encoding="utf-8") as f:
        reader = list(csv.DictReader(f))
        assert len(reader) == 1
        assert reader[0]["Recruiter / Poster"] == "Priya Sharma"
        assert reader[0]["Job Category"] == "Data Engineering"
        assert reader[0]["Work Arrangement"] == "Remote"
        assert "priya.sharma@bigdatacorp.in" in reader[0]["Extracted Emails"]
        assert "+91 99887 76655" in reader[0]["Extracted Phones"]


def test_query_prioritization_data_engineering_first():
    """Validates that Data Engineering queries are always given Tier 1 top priority."""
    from recruiter_lead_miner import DEFAULT_RECRUITER_QUERIES

    def get_query_priority(q: str) -> int:
        ql = q.lower()
        if any(k in ql for k in ["data engineer", "pyspark", "databricks", "snowflake", "lakehouse"]):
            return 1
        if any(k in ql for k in ["data analyst", "power bi", "tableau"]):
            return 2
        if any(k in ql for k in ["data scientist", "machine learning", "ml", "ai", "llm"]):
            return 3
        if any(k in ql for k in ["sde", "software engineer", "backend developer", "java developer", "python developer"]):
            return 4
        if any(k in ql for k in ["full stack", "mern"]):
            return 5
        if any(k in ql for k in ["mobile", "flutter", "react native", "android", "ios"]):
            return 6
        return 7

    sorted_queries = sorted(DEFAULT_RECRUITER_QUERIES, key=get_query_priority)

    # First queries MUST be Data Engineering
    assert "data engineer" in sorted_queries[0].lower() or "pyspark" in sorted_queries[0].lower()

    # Full stack or mobile MUST NOT appear before Data Engineering
    first_de_idx = min(i for i, q in enumerate(sorted_queries) if "data engineer" in q.lower())
    first_fs_idx = min(i for i, q in enumerate(sorted_queries) if "full stack" in q.lower())
    assert first_de_idx < first_fs_idx
