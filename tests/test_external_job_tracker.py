import os
import pytest
from unittest.mock import MagicMock
from external_job_tracker import (
    normalize_string,
    matches_company_list,
    calculate_job_priority,
    record_external_job,
    sort_external_jobs_csv,
    load_external_jobs,
    load_external_job_ids,
    extract_external_apply_url,
    get_external_job_stats,
    DEFAULT_TIER_1_COMPANIES,
    DEFAULT_TIER_2_COMPANIES,
)


def test_normalize_string():
    assert normalize_string("Google LLC") == "google"
    assert normalize_string("Amazon Web Services (AWS) Inc.") == "amazon web services aws"
    assert normalize_string("Databricks India Pvt Ltd") == "databricks"


def test_matches_company_list():
    assert matches_company_list("Google India Pvt Ltd", DEFAULT_TIER_1_COMPANIES) is True
    assert matches_company_list("Databricks Inc", DEFAULT_TIER_1_COMPANIES) is True
    assert matches_company_list("Microsoft Corporation", DEFAULT_TIER_1_COMPANIES) is True
    assert matches_company_list("Swiggy (Bundl Technologies)", DEFAULT_TIER_2_COMPANIES) is True
    assert matches_company_list("JPMorgan Chase & Co.", DEFAULT_TIER_2_COMPANIES) is True
    assert matches_company_list("A.P. Moller - Maersk", DEFAULT_TIER_2_COMPANIES) is True
    assert matches_company_list("Unknown Local Startup LLC", DEFAULT_TIER_1_COMPANIES) is False


def test_calculate_job_priority_tiers():
    # Tier 1 + Gurugram + PySpark -> Top score
    score1, label1 = calculate_job_priority("Google", "PySpark Data Engineer", "Gurugram, Haryana, India")
    assert score1 >= 125
    assert "Tier 1" in label1

    # Tier 2 + Remote + Databricks
    score2, label2 = calculate_job_priority("Swiggy", "Databricks Developer", "Remote")
    assert score2 >= 100
    assert "Tier 1" in label2 or "Tier 2" in label2

    # Tier 3 (Other) + Hyderabad
    score3, label3 = calculate_job_priority("SmallBiz Tech", "Data Engineer", "Hyderabad, India")
    assert score3 < score1
    assert "Tier 3" in label3


def test_record_and_deduplication(tmp_path):
    test_csv = str(tmp_path / "test_ext_jobs.csv")

    # Record first job
    added = record_external_job(
        job_id="11111",
        title="PySpark Developer",
        company="Microsoft",
        location="Gurugram, India",
        job_url="https://www.linkedin.com/jobs/view/11111/?trackingId=abc",
        external_url="https://careers.microsoft.com/job/11111",
        experience="3-5 YOE",
        csv_path=test_csv,
    )
    assert added is True

    # Duplicate Job ID
    added_dup = record_external_job(
        job_id="11111",
        title="PySpark Developer",
        company="Microsoft",
        location="Gurugram, India",
        job_url="https://www.linkedin.com/jobs/view/11111/",
        csv_path=test_csv,
    )
    assert added_dup is False

    # Duplicate Job URL (with clean URL check)
    added_dup_url = record_external_job(
        job_id="22222",
        title="Data Engineer",
        company="Amazon",
        location="Remote",
        job_url="https://www.linkedin.com/jobs/view/11111/?someOtherParam=123",
        csv_path=test_csv,
    )
    assert added_dup_url is False

    # Check loaded jobs
    jobs = load_external_jobs(test_csv)
    assert len(jobs) == 1
    assert jobs[0]["Company"] == "Microsoft"
    assert jobs[0]["Status"] == "Pending Manual Apply"
    assert jobs[0]["Experience Requirement"] == "3-5 YOE"


def test_sorting_by_priority(tmp_path):
    test_csv = str(tmp_path / "test_sort_jobs.csv")

    # Add lower priority job first
    record_external_job(
        job_id="low_1",
        title="Data Analyst",
        company="Local Co",
        location="Indore",
        job_url="https://linkedin.com/jobs/view/low1",
        csv_path=test_csv,
    )

    # Add Tier 1 job second
    record_external_job(
        job_id="high_1",
        title="Senior PySpark Data Engineer",
        company="Google",
        location="Gurugram",
        job_url="https://linkedin.com/jobs/view/high1",
        csv_path=test_csv,
    )

    # Verify high priority job is at index 0 after auto-sorting
    jobs = load_external_jobs(test_csv)
    assert len(jobs) == 2
    assert jobs[0]["Job ID"] == "high_1"
    assert jobs[0]["Company"] == "Google"
    assert jobs[1]["Job ID"] == "low_1"


def test_extract_external_apply_url():
    mock_driver = MagicMock()
    mock_anchor = MagicMock()
    mock_anchor.get_attribute.side_effect = lambda attr: "https://careers.google.com/jobs/123" if attr == "href" else None
    mock_driver.find_elements.return_value = [mock_anchor]

    url = extract_external_apply_url(mock_driver)
    assert url == "https://careers.google.com/jobs/123"


def test_stats_reporting(tmp_path):
    test_csv = str(tmp_path / "test_stats_jobs.csv")
    record_external_job(
        job_id="job_g",
        title="Data Engineer",
        company="Google",
        location="Gurugram",
        job_url="https://linkedin.com/jobs/view/g",
        csv_path=test_csv,
    )
    record_external_job(
        job_id="job_s",
        title="PySpark Developer",
        company="Swiggy",
        location="Remote",
        job_url="https://linkedin.com/jobs/view/s",
        csv_path=test_csv,
    )

    stats = get_external_job_stats(test_csv)
    assert stats["total"] == 2
    assert stats["pending"] == 2
    assert stats["applied"] == 0


def test_search_and_apply_stage_tracks_external_jobs(tmp_path, monkeypatch):
    from unittest.mock import patch
    import job_applier
    import external_job_tracker

    test_applied_csv = str(tmp_path / "test_applied.csv")
    test_ext_csv = str(tmp_path / "test_external.csv")
    monkeypatch.setattr(job_applier, "APPLIED_JOBS_CSV", test_applied_csv)
    monkeypatch.setattr(external_job_tracker, "EXTERNAL_JOBS_CSV", test_ext_csv)
    monkeypatch.setattr(job_applier, "safe_get", lambda driver, url, timeout: None)

    mock_driver = MagicMock()

    # Two cards on page: one Easy Apply, one External
    fake_cards_data = [
        {
            "job_id": "1001",
            "title": "Data Engineer",
            "company": "EasyCorp",
            "location": "Gurugram, India",
            "job_url": "https://linkedin.com/jobs/view/1001",
            "has_easy_apply": True,
        },
        {
            "job_id": "1002",
            "title": "PySpark Data Engineer",
            "company": "Google",
            "location": "Gurugram, India",
            "job_url": "https://linkedin.com/jobs/view/1002",
            "has_easy_apply": False,
        }
    ]

    mock_btn = MagicMock()
    mock_btn.text = "Easy Apply"
    mock_btn.get_attribute.return_value = "Easy Apply"

    config = {
        "search": {
            "search_terms": ["Data Engineer"],
            "locations": ["Gurugram"],
            "title_mandatory_words": ["data engineer"],
            "title_bad_words": ["intern"],
            "min_experience": 1,
            "max_experience": 6,
            "max_applications_per_run": 5,
            "max_pages_per_keyword": 1,
            "easy_apply_only": False,
        },
        "personals": {"total_experience_years": 3},
        "settings": {"pause_between_applications_min_sec": 0, "pause_between_applications_max_sec": 0},
        "external_jobs": {"enabled": True}
    }

    ext_set = set()
    run_ext_list = []
    run_app_list = []

    with patch("job_applier.extract_card_metadata", return_value=fake_cards_data), \
         patch("job_applier.find_easy_apply_button", return_value=mock_btn), \
         patch("job_applier.solve_easy_apply_modal", return_value=True):

        applied = job_applier.search_and_apply_stage(
            driver=mock_driver,
            config=config,
            stage_name="Test Stage",
            stage_locations=["Gurugram"],
            applied_set=set(),
            total_applied=0,
            max_apps=5,
            stage_max_pages=1,
            run_applied_list=run_app_list,
            run_external_list=run_ext_list,
            external_jobs_set=ext_set,
        )

    # 1 Easy Apply succeeded
    assert applied == 1
    assert len(run_app_list) == 1
    assert run_app_list[0]["id"] == "1001"

    # 1 External Job tracked
    assert len(run_ext_list) == 1
    assert run_ext_list[0]["company"] == "Google"
    assert "Tier 1" in run_ext_list[0]["tier"]

    # Verify external CSV was written & sorted
    ext_jobs = external_job_tracker.load_external_jobs(test_ext_csv)
    assert len(ext_jobs) == 1
    assert ext_jobs[0]["Job ID"] == "1002"
    assert ext_jobs[0]["Company"] == "Google"
    assert ext_jobs[0]["Status"] == "Pending Manual Apply"

