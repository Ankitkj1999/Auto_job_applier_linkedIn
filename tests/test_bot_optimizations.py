import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import easy_apply_handler as eah
import job_applier
from post_engager import is_hiring_post
from search_engine import build_linkedin_search_url


def _load_cfg():
    return {
        "personals": {
            "current_city": "Gurugram",
            "current_country": "India",
            "country_code": "+91",
            "current_ctc_lpa": 20,
            "expected_ctc_lpa": 24,
            "notice_period_days": 30,
            "total_experience_years": 3.5,
            "gender": "Male",
            "graduation_year": "2023",
            "highest_qualification": "B.Tech",
            "education_stream": "Computer Science and Engineering",
            "current_designation": "Data Engineer",
            "require_visa": "No",
            "legally_authorized": "Yes",
            "authorized_in_foreign": "No",
        },
        "skills_experience": {
            "python": 3,
            "sql": 3,
            "pyspark": 3,
            "databricks": 3,
            "aws": 3,
        },
    }


def test_screening_answers_no_disqualifiers():
    cfg = _load_cfg()
    p = cfg["personals"]
    s = cfg["skills_experience"]

    # Compliance & work mode
    assert eah.resolve_text_answer("Are you willing to undergo a background check, in accordance with local law/regulations?", p, s) == "Yes"
    assert eah.resolve_text_answer("Are you willing to take a drug test, in accordance with local law/regulations?", p, s) == "Yes"
    assert eah.resolve_text_answer("I do hereby attest that this information is true, accurate and complete to the best of my knowledge.", p, s) == "Yes"
    assert eah.resolve_text_answer("Are you comfortable working in a hybrid setting?", p, s) == "Yes"
    assert eah.resolve_text_answer("Are you comfortable working in a remote setting?", p, s) == "Yes"

    # Employee / interview affiliation
    assert eah.resolve_text_answer("Are you currently an employee of Porch or any of its subsidiaries?", p, s) == "No"
    assert eah.resolve_text_answer("Have you previously been an employee of Porch or any of its subsidiaries?", p, s) == "No"
    assert eah.resolve_text_answer("Have you previously attended any interview with Techwave ?", p, s) == "No"

    # 'biological' must NOT trigger 'bio' -> headline; conflict detail returns N/A
    conflict_q = (
        "If yes, please provide their name(s), their relationship to you and department(s) they work in "
        "(Family or Close Friend: e.g., biological or legal family)"
    )
    assert eah.resolve_text_answer(conflict_q, p, s) == "N/A"

    # Current vs expected annual CTC
    assert eah.resolve_text_answer("What is your current annual CTC (Fixed + Variable) in INR?", p, s) == "2000000"
    assert eah.resolve_text_answer("What is your expected annual CTC (INR)?", p, s) == "2400000"
    assert eah.resolve_text_answer("What is your Current Salary | Expected Salary in Lacs per annum?", p, s) == "20 / 24"

    # Hourly rate
    assert eah.resolve_text_answer("What is your expected hourly rate?", p, s) == "25"

    # Foreign work auth ISO codes
    for code in ["GB", "SG", "DE", "JP", "PT", "US"]:
        assert eah.resolve_text_answer(f"Are you legally authorized to work in {code}?", p, s) == "No"
    assert eah.resolve_text_answer("Are you legally authorized to work in IN?", p, s) == "Yes"

    # Language proficiency
    assert eah.resolve_text_answer("What is your level of proficiency in eng?", p, s) == "Native or bilingual"
    assert eah.resolve_text_answer("What is your level of proficiency in spa?", p, s) == "None"
    assert eah.resolve_text_answer("What is your level of proficiency in ron?", p, s) == "None"

    # Gender & preferred location
    assert eah.resolve_text_answer("Gender*", p, s) == "Male"
    assert eah.resolve_text_answer("What is your preferred working location?*", p, s) == "Gurugram"


def test_adobe_does_not_trigger_dob_date():
    cfg = _load_cfg()
    p = cfg["personals"]
    is_date, val = eah.detect_and_resolve_date_field(
        None,
        label="How many years of work experience do you have with Adobe Analytics?",
        placeholder="",
        personals=p,
    )
    assert is_date is False
    assert val == ""
    assert eah.format_date_dynamically(datetime(2026, 11, 29), "ddmmyyyy") == "29112026"


def _make_select(sel_id, label_text, option_texts):
    sel = MagicMock()
    sel.is_displayed.return_value = True
    sel.tag_name = "select"
    sel.get_attribute.side_effect = lambda a: sel_id if a == "id" else ""
    from selenium.common.exceptions import NoSuchElementException
    sel.find_element.side_effect = NoSuchElementException("not found")

    opts = []
    for idx, txt in enumerate(option_texts):
        o = MagicMock()
        o.text = txt
        o.is_selected.return_value = False
        o.get_attribute.side_effect = lambda a, i=idx, t=txt: str(i) if a == "index" else (t if a == "value" else "")
        opts.append(o)

    def _find_opts(by, val):
        if "normalize-space" in val:
            return [o for o in opts if f'"{o.text}"' in val or f"'{o.text}'" in val]
        return opts

    sel.find_elements.side_effect = _find_opts

    modal = MagicMock()
    lbl = MagicMock()
    lbl.text = label_text
    modal.find_element.return_value = lbl
    modal.find_elements.return_value = [sel]
    return modal, sel, opts


def test_dropdown_semantic_and_word_boundary_matching():
    cfg = _load_cfg()
    p = cfg["personals"]
    s = cfg["skills_experience"]
    drv = MagicMock()

    # 1. Gender: must pick Male, never Female
    modal, _, opts = _make_select("g1", "Gender*", ["Select an option", "Female", "Male", "Prefer not to say"])
    eah.fill_dropdown_fields(modal, p, s, driver=drv)
    assert opts[2].click.called
    assert not opts[1].click.called

    # 2. Highest education: must pick Bachelor's Degree, never No formal education
    modal, _, opts = _make_select("e1", "What is your highest level of education completed?*", ["Select an option", "No formal education", "Bachelor's Degree", "Master's Degree"])
    eah.fill_dropdown_fields(modal, p, s, driver=drv)
    assert opts[2].click.called

    # 3. Field of study: must pick Computer Science, never Medical Technology
    modal, _, opts = _make_select("f1", "Education Field of Study", ["Select an option", "Accounting", "Medical Technology", "Computer Science"])
    eah.fill_dropdown_fields(modal, p, s, driver=drv)
    assert opts[3].click.called

    # 4. Current Job Title: must pick Data Engineer, never Fresher
    modal, _, opts = _make_select("t1", "Current Job Title", ["Select an option", "Fresher", "Data Engineer", "Manager"])
    eah.fill_dropdown_fields(modal, p, s, driver=drv)
    assert opts[2].click.called

    # 5. Numeric 4 must not match 2034
    modal, _, opts = _make_select("y1", "Years of experience", ["Select an option", "2034", "4 years"])
    eah.fill_dropdown_fields(modal, p, s, driver=drv)
    assert opts[2].click.called

    # 6. Opaque React _r_o1_ / _r_o3_ Month/Year dropdowns must not pick Month/2034
    modal, _, opts = _make_select("_r_o1_", "", ["Month", "January", "June", "December"])
    eah.fill_dropdown_fields(modal, p, s, driver=drv)
    assert opts[2].click.called

    modal, _, opts = _make_select("_r_o3_", "", ["Year", "2034", "2024", "2023"])
    eah.fill_dropdown_fields(modal, p, s, driver=drv)
    assert opts[3].click.called


def test_fill_radio_skips_resume_containers_before_iterating():
    r_resume = MagicMock()
    r_resume.get_attribute.side_effect = lambda a: "Sample_Resume.pdf" if a == "aria-label" else "resume_group"

    container = MagicMock()
    container.is_displayed.return_value = True
    container.get_attribute.return_value = "jobs-document-upload__container"
    container.text = ""
    container.find_elements.return_value = [r_resume]

    modal = MagicMock()
    modal.find_elements.side_effect = lambda by, val: [container] if "fieldset" in val else [r_resume]

    eah.fill_radio_fields(modal, {}, {})
    # Never clicked resume radio inside fill_radio_fields
    assert not r_resume.click.called


def test_modal_stall_breaker_exits_early(monkeypatch):
    monkeypatch.setattr(eah.time, "sleep", lambda *_: None)
    next_btn = MagicMock()
    next_btn.is_displayed.return_value = True
    next_btn.text = "Next"

    modal = MagicMock()
    modal.is_displayed.return_value = True
    modal.text = "Contact info\nEmail*\nPhone*\nNext"
    modal.find_elements.side_effect = lambda by, val: [next_btn] if "Next" in val else []

    driver = MagicMock()
    driver.find_elements.side_effect = lambda by, val: [modal] if "dialog" in val else []

    result = eah._solve_easy_apply_modal_internal(driver, {"personals": {}, "skills_experience": {}}, max_steps=10)
    assert result is False
    # Stalls on 3rd identical screen (2 repeats) instead of looping all 10 steps
    assert next_btn.click.call_count <= 3


def test_failed_jobs_cooldown_and_stage_location_filter(tmp_path, monkeypatch):
    failed_csv = tmp_path / "failed_jobs.csv"
    monkeypatch.setattr(job_applier, "FAILED_JOBS_CSV", str(failed_csv))

    job_applier.record_failed_job("111", "Data Engineer", "ValGenesis", "Chennai", "https://linkedin.com/jobs/view/111/")
    # Add an expired entry > 7 days old
    old_dt = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    with open(failed_csv, "a", encoding="utf-8") as f:
        f.write(f"{old_dt},222,Old Job,OldCo,Delhi,Modal Incomplete,https://linkedin.com/jobs/view/222/\n")

    failed_ids = job_applier.load_failed_job_ids(cooldown_days=7)
    assert "111" in failed_ids
    assert "222" not in failed_ids

    assert job_applier.is_location_eligible_for_stage("Stage 1: Primary Target Hubs (Delhi NCR)", "Gurugram, Haryana, India") is True
    assert job_applier.is_location_eligible_for_stage("Stage 1: Primary Target Hubs (Delhi NCR)", "Chennai (On-site)") is False
    assert job_applier.is_location_eligible_for_stage("Stage 1: Primary Target Hubs (Delhi NCR)", "Bengaluru (On-site)") is False
    assert job_applier.is_location_eligible_for_stage("Stage 1: Primary Target Hubs (Delhi NCR)", "India (Remote)") is True


def test_post_engager_empty_snippet_rejected_and_city_distance():
    ok, _ = is_hiring_post("")
    assert ok is False
    ok2, _ = is_hiring_post("   ")
    assert ok2 is False

    url = build_linkedin_search_url("Data Engineer", "Gurugram, Haryana, India")
    assert "distance=25" in url
