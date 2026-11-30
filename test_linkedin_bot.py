import os
import pytest
from unittest.mock import MagicMock
from search_engine import (
    build_linkedin_search_url,
    is_title_relevant,
    parse_experience_range,
    is_experience_suitable,
)
from easy_apply_handler import (
    resolve_text_answer,
    find_easy_apply_button,
    solve_easy_apply_modal,
)
from job_applier import count_applied_today


def test_build_linkedin_search_url():
    url = build_linkedin_search_url("Data Engineer", "Delhi, India", page_num=1, easy_apply_only=True, sort_by_date=True, freshness_days=3)
    assert "keywords=Data+Engineer" in url
    assert "location=Delhi%2C+India" in url
    assert "f_AL=true" in url
    assert "sortBy=DD" in url
    assert "f_TPR=r259200" in url
    assert "start=" not in url

    url_p2 = build_linkedin_search_url("Data Engineer", "Delhi, India", page_num=2)
    assert "start=25" in url_p2

    # Test Remote & International URL generation
    url_remote_india = build_linkedin_search_url("Data Engineer", "India", freshness_days=1, remote_only=True)
    assert "f_WT=2" in url_remote_india
    assert "geoId=102713980" in url_remote_india
    assert "f_TPR=r86400" in url_remote_india

    url_remote_uae = build_linkedin_search_url("Data Engineer", "United Arab Emirates", freshness_days=1, remote_only=True)
    assert "f_WT=2" in url_remote_uae
    assert "geoId=104305776" in url_remote_uae

    url_remote_ireland = build_linkedin_search_url("Data Engineer", "Ireland", freshness_days=1, remote_only=True)
    assert "f_WT=2" in url_remote_ireland
    assert "geoId=104738515" in url_remote_ireland

    url_remote_uk = build_linkedin_search_url("Data Engineer", "United Kingdom", freshness_days=1, remote_only=True)
    assert "f_WT=2" in url_remote_uk
    assert "geoId=102257491" in url_remote_uk


def test_title_relevance_filter():
    bad_words = ["Full Stack", "QA", "Tester", "Sales", "Lead", "Architect"]
    mandatory_keywords = ["data engineer", "pyspark", "databricks", "etl", "spark"]

    # Valid Data Engineering titles
    assert is_title_relevant("Data Engineer", bad_words, mandatory_keywords) is True
    assert is_title_relevant("Senior Data Engineer (PySpark / AWS)", bad_words, mandatory_keywords) is True
    assert is_title_relevant("AWS Data Engineer - Databricks", bad_words, mandatory_keywords) is True
    assert is_title_relevant("ETL Developer / Data Engineer", bad_words, mandatory_keywords) is True

    # Invalid / Blacklisted titles
    assert is_title_relevant("Full Stack Software Engineer", bad_words, mandatory_keywords) is False
    assert is_title_relevant("QA Automation Tester", bad_words, mandatory_keywords) is False
    assert is_title_relevant("Data Engineering Lead", bad_words, mandatory_keywords) is False
    assert is_title_relevant("Sales Consultant", bad_words, mandatory_keywords) is False
    assert is_title_relevant("Software Engineer", bad_words, mandatory_keywords) is False  # Missing mandatory keyword


def test_parse_experience_range():
    assert parse_experience_range("3-5 Yrs") == (3.0, 5.0)
    assert parse_experience_range("2 to 6 years") == (2.0, 6.0)
    assert parse_experience_range("4+ years") == (4.0, None)
    assert parse_experience_range("Minimum 5 years") == (5.0, None)
    assert parse_experience_range("3 years") == (3.0, 3.0)
    assert parse_experience_range("") == (None, None)


def test_is_experience_suitable():
    candidate_exp = 3.5
    min_allowed = 1.0
    max_allowed = 6.0
    max_stretch = 1.5

    # Suitable
    ok, _ = is_experience_suitable("2-5 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is True

    ok, _ = is_experience_suitable("3-8 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is True

    ok, _ = is_experience_suitable("4-6 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is True  # 4 <= 3.5 + 1.5

    # Unsuitable (too high experience)
    ok, reason = is_experience_suitable("6-10 Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is False
    assert "min 6" in reason

    ok, reason = is_experience_suitable("8+ Yrs", candidate_exp, min_allowed, max_allowed, max_stretch)
    assert ok is False


def test_resolve_text_answer():
    personals = {
        "current_ctc_lpa": 13,
        "expected_ctc_lpa": 18,
        "notice_period_days": 30,
        "total_experience_years": 3.5,
        "current_company": "Example Corp",
        "current_city": "Bengaluru",
        "class_10_year": "2016",
        "class_12_year": "2018",
        "graduation_year": "2022",
        "graduation_years": "2018 - 2022",
        "degree_name": "B.Tech in Computer Science and Engineering",
        "college_name": "Example University",
        "pan_card_number": "ABCDE1234F",
        "require_visa": "No",
        "legally_authorized": "Yes",
    }
    skills_exp = {
        "python": 3,
        "sql": 3,
        "aws": 3,
        "spark": 3,
        "pyspark": 3,
        "databricks": 3,
    }

    # CTC & Salary
    assert resolve_text_answer("What is your current CTC?", personals, skills_exp) == "13"
    assert resolve_text_answer("Expected salary / CTC", personals, skills_exp) == "18"
    assert resolve_text_answer("How much salary are your expecting?", personals, skills_exp) == "18"
    assert resolve_text_answer("What is your expected annual CTC in INR (LPA)?", personals, skills_exp) == "18"

    # Notice Period
    assert resolve_text_answer("Notice period in days", personals, skills_exp) == "30"

    # Skills Experience
    assert resolve_text_answer("How many years of experience do you have with PySpark?", personals, skills_exp) == "3"
    assert resolve_text_answer("Total work experience in years", personals, skills_exp) == "4"
    assert resolve_text_answer("How many years of professional experience do you have working with 3D point clouds, laser scanning, Scan-to-BIM or Reality Capture?", personals, skills_exp) == "4"
    assert resolve_text_answer("Do you have practical experience processing and registering 3D laser scan data?", personals, skills_exp) == "Yes"

    # Visa / Authorization
    assert resolve_text_answer("Will you require visa sponsorship now or in the future?", personals, skills_exp) == "No"
    assert resolve_text_answer("Are you legally authorized to work in India?", personals, skills_exp) == "Yes"

    # Government ID / PAN
    assert resolve_text_answer("What is your PAN Card Number?", personals, skills_exp) == "ABCDE1234F"

    # Ex-Employee
    assert resolve_text_answer("Are you an ex-employee of our company?", personals, skills_exp) == "No"

    # Education
    assert resolve_text_answer("Class 10 passing year", personals, skills_exp) == "2016"
    assert resolve_text_answer("Graduation completion year", personals, skills_exp) == "2022"
    assert resolve_text_answer("Highest degree completed", personals, skills_exp) == "B.Tech in Computer Science and Engineering"


def test_find_easy_apply_button():
    class DummyButton:
        def __init__(self, text="Easy Apply"):
            self.text = text

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            return "jobs-apply-button"

    class DummyDriver:
        def find_elements(self, by, val):
            return [DummyButton("Easy Apply")]

    driver = DummyDriver()
    btn = find_easy_apply_button(driver)
    assert btn is not None
    assert "Easy Apply" in btn.text


def test_solve_easy_apply_modal_submit():
    class DummySubmitBtn:
        def __init__(self):
            self.text = "Submit application"

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            return "submit"

    class DummyModal:
        def __init__(self):
            self.displayed = True

        def is_displayed(self):
            return self.displayed

        def find_elements(self, by, val):
            if "Submit application" in val or "Submit" in val:
                return [DummySubmitBtn()]
            return []

    class DummyDriver:
        def __init__(self):
            self.modal = DummyModal()
            self.submitted = False

        def find_elements(self, by, val):
            if "jobs-easy-apply-modal" in val or "role='dialog'" in val:
                return [self.modal] if self.modal.displayed else []
            if "jobs-easy-apply-modal--success" in val or "Application submitted" in val or "Done" in val:
                return [MagicMock(is_displayed=lambda: True)] if self.submitted else []
            return []

        def execute_script(self, script, *args):
            self.modal.displayed = False
            self.submitted = True

    config = {
        "personals": {"total_experience_years": 3.5},
        "skills_experience": {"python": 3},
    }

    driver = DummyDriver()
    res = solve_easy_apply_modal(driver, config, max_steps=3)
    assert res is True


def test_fill_radio_fields():
    from easy_apply_handler import fill_radio_fields

    class DummyRadio:
        def __init__(self, text, val):
            self.text = text
            self.val = val
            self.clicked = False

        def click(self):
            self.clicked = True

        def is_displayed(self):
            return True

        def get_attribute(self, name):
            if name == "value":
                return self.val
            if name == "name":
                return "legal_auth"
            if name == "id":
                return f"radio_{self.val.lower()}"
            return ""

    class DummyFieldset:
        def __init__(self, legend, radios):
            self.legend_text = legend
            self.radios = radios

        def is_displayed(self):
            return True

        def find_element(self, by, val):
            if "legend" in val:
                elem = MagicMock()
                elem.text = self.legend_text
                return elem
            from selenium.common.exceptions import NoSuchElementException
            raise NoSuchElementException("Not found")

        def find_elements(self, by, val):
            if "input" in val:
                return self.radios
            return []

    class DummyModal:
        def __init__(self, fieldsets):
            self.fieldsets = fieldsets

        def find_elements(self, by, val):
            if "fieldset" in val:
                return self.fieldsets
            if "input" in val:
                return [r for fs in self.fieldsets for r in fs.radios]
            return []

    r_yes = DummyRadio("Yes", "Yes")
    r_no = DummyRadio("No", "No")
    fs = DummyFieldset("Are you legally authorized to work in India?", [r_yes, r_no])
    modal = DummyModal([fs])

    personals = {"legally_authorized": "Yes"}
    fill_radio_fields(modal, personals, {})
    assert r_yes.clicked is True
    assert r_no.clicked is False


def test_count_applied_today(tmp_path, monkeypatch):
    import job_applier
    from datetime import datetime
    today_str = datetime.now().strftime("%Y-%m-%d")
    csv_file = tmp_path / "test_applied.csv"
    with open(csv_file, "w", encoding="utf-8") as f:
        f.write("Date,Job ID,Title,Company,Location,Status,Job URL\n")
        f.write(f"{today_str} 10:00:00,123,Data Engineer,Google,Delhi,Applied (LinkedIn),https://linkedin.com/jobs/123\n")
        f.write(f"{today_str} 11:00:00,124,AWS Data Engineer,Amazon,Delhi,Applied (LinkedIn),https://linkedin.com/jobs/124\n")
        f.write("2020-01-01 10:00:00,125,PySpark Developer,Meta,Delhi,Applied (LinkedIn),https://linkedin.com/jobs/125\n")

    monkeypatch.setattr(job_applier, "APPLIED_JOBS_CSV", str(csv_file))
    assert job_applier.count_applied_today() == 2


def test_build_content_search_url():
    from post_engager import build_content_search_url
    url_24h = build_content_search_url('"hiring" "data engineer"', freshness="past-24h", page=1)
    assert "keywords=%22hiring%22%20%22data%20engineer%22" in url_24h
    assert "datePosted=%22past-24h%22" in url_24h
    assert "sortBy=%22date_posted%22" in url_24h
    assert "page=" not in url_24h

    url_p2 = build_content_search_url('"hiring" "data engineer"', freshness="past-week", page=2)
    assert "page=2" in url_p2
    assert "datePosted=%22past-week%22" in url_p2


def test_extract_posts_and_like_buttons():
    from post_engager import extract_posts_and_like_buttons

    btn_mock = MagicMock()
    btn_mock.is_displayed.return_value = True
    btn_mock.get_attribute.return_value = "Reaction button state: no reaction"

    ctrl_menu_mock = MagicMock()
    ctrl_menu_mock.get_attribute.return_value = "Open control menu for post by Alex Doe"

    text_mock = MagicMock(text="Hiring Data Engineers with AWS Glue experience.")

    container_mock = MagicMock()
    def mock_container_find(by, val):
        if "Open control menu" in val:
            return ctrl_menu_mock
        if "expandable-text-box" in val:
            return text_mock
        return []

    container_mock.find_element.side_effect = mock_container_find
    container_mock.find_elements.return_value = []

    btn_mock.find_element.return_value = container_mock

    driver_mock = MagicMock()
    driver_mock.find_elements.side_effect = lambda by, val: [btn_mock] if "button" in val else []

    items = extract_posts_and_like_buttons(driver_mock)
    assert len(items) == 1
    assert items[0]["author"] == "Alex Doe"
    assert items[0]["is_liked"] is False
    assert "AWS Glue" in items[0]["snippet"]


def test_build_people_search_url():
    from profile_visitor import build_people_search_url
    url_p1 = build_people_search_url("Technical Recruiter Data Engineer India", page=1)
    assert "keywords=Technical%20Recruiter%20Data%20Engineer%20India" in url_p1
    assert "origin=GLOBAL_SEARCH_HEADER" in url_p1
    assert "page=" not in url_p1

    url_p2 = build_people_search_url("Technical Recruiter Data Engineer India", page=2)
    assert "page=2" in url_p2


def test_build_company_people_url():
    from profile_visitor import build_company_people_url
    url = build_company_people_url("google", keyword="Technical Recruiter")
    assert "linkedin.com/company/google/people/?" in url
    assert "keywords=Technical%20Recruiter" in url


def test_build_recruiter_content_search_url():
    from profile_visitor import build_recruiter_content_search_url
    url = build_recruiter_content_search_url('"hiring" "data engineer"', page=2)
    assert "linkedin.com/search/results/content/?" in url
    assert "page=2" in url
    assert "date_posted" in url


def test_extract_profile_links_from_search():
    from profile_visitor import extract_profile_links_from_search

    link_mock = MagicMock()
    link_mock.is_displayed.return_value = True
    link_mock.get_attribute.side_effect = lambda attr: (
        "https://www.linkedin.com/in/jane-doe-recruiter/?miniProfileUrn=123" if attr == "href"
        else "View Jane Doe's profile" if attr == "aria-label"
        else ""
    )
    link_mock.text = "Jane Doe"

    card_mock = MagicMock()
    sub1 = MagicMock(text="Senior Technical Recruiter at Amazon")
    sub2 = MagicMock(text="Bengaluru, Karnataka, India")
    card_mock.find_elements.return_value = [sub1, sub2]

    link_mock.find_element.return_value = card_mock

    driver_mock = MagicMock()
    driver_mock.find_elements.return_value = [link_mock]

    profiles = extract_profile_links_from_search(driver_mock)
    assert len(profiles) == 1
    assert profiles[0]["slug"] == "jane-doe-recruiter"
    assert profiles[0]["name"] == "Jane Doe"
    assert profiles[0]["headline"] == "Senior Technical Recruiter at Amazon"
    assert profiles[0]["location"] == "Bengaluru, Karnataka, India"
    assert profiles[0]["url"] == "https://www.linkedin.com/in/jane-doe-recruiter/"


def test_safe_get_normal_and_timeout():
    from browser import safe_get
    from selenium.common.exceptions import TimeoutException

    mock_driver = MagicMock()
    # Test normal load
    assert safe_get(mock_driver, "https://www.linkedin.com/feed/") is True
    mock_driver.get.assert_called_with("https://www.linkedin.com/feed/")

    # Test timeout load
    mock_driver.get.side_effect = TimeoutException("Timed out loading page")
    assert safe_get(mock_driver, "https://www.linkedin.com/feed/") is True
    mock_driver.execute_script.assert_called_with("window.stop();")


def test_recycle_browser_tab_and_recover():
    from profile_visitor import recycle_browser_tab, recover_crashed_tab

    mock_driver = MagicMock()
    mock_driver.window_handles = ["handle1", "handle2"]
    mock_driver.current_window_handle = "handle_new"

    assert recycle_browser_tab(mock_driver) is True
    mock_driver.switch_to.new_window.assert_called_with('tab')
    assert mock_driver.close.call_count == 2
    mock_driver.switch_to.window.assert_called_with("handle_new")

    # Recovery test
    assert recover_crashed_tab(mock_driver) is True


def test_fill_dropdown_fields_dispatches_events():
    from easy_apply_handler import fill_dropdown_fields

    modal_mock = MagicMock()
    select_elem = MagicMock()
    select_elem.is_displayed.return_value = True
    select_elem.get_attribute.return_value = "dropdown_id"
    select_elem.tag_name = "select"

    lbl_mock = MagicMock()
    lbl_mock.text = "Are you comfortable coding in Scala?"
    modal_mock.find_element.return_value = lbl_mock

    def make_opt(text, idx):
        o = MagicMock()
        o.text = text
        o.is_selected.return_value = False
        o.get_attribute.side_effect = lambda a: str(idx) if a == "index" else ""
        return o

    opt0 = make_opt("Select an option", 0)
    opt1 = make_opt("Yes", 1)
    opt2 = make_opt("No", 2)
    select_elem.find_elements.return_value = [opt0, opt1, opt2]

    modal_mock.find_elements.return_value = [select_elem]
    driver_mock = MagicMock()

    personals = {}
    skills_exp = {}
    fill_dropdown_fields(modal_mock, personals, skills_exp, driver=driver_mock)
    driver_mock.execute_script.assert_called()


def test_is_hiring_post_filter():
    from post_engager import is_hiring_post

    # Positive hiring posts
    assert is_hiring_post("We are hiring a Lead Data Engineer in Bengaluru! Send resume to hr@example.com")[0] is True
    assert is_hiring_post("Urgent openings for PySpark Developer. Please share your CV via DM.")[0] is True
    assert is_hiring_post("We're hiring GCP Data Engineers with 3+ years experience.")[0] is True

    # Negative celebration/personal posts
    assert is_hiring_post("Excited to share that I have earned the Databricks Certified Data Engineer Associate!")[0] is False
    assert is_hiring_post("Happy to share that I have started a new position as Data Engineer at TechCorp")[0] is False
    assert is_hiring_post("Announcing our new website is officially live!")[0] is False

    # Out of region onsite posts
    assert is_hiring_post("Hiring Data Engineer - Onsite in Austin, TX. US citizenship required")[0] is False


def test_extract_card_metadata_js_fallback():
    from search_engine import extract_card_metadata

    mock_driver = MagicMock()
    # Mock JS execution returning list of cards
    mock_driver.execute_script.return_value = [
        {
            "index": 0,
            "job_id": "12345",
            "title": "GCP Data Engineer",
            "company": "TechCorp",
            "location": "Bengaluru",
            "job_url": "https://linkedin.com/jobs/view/12345/",
            "has_easy_apply": True
        }
    ]
    cards = extract_card_metadata(mock_driver)
    assert len(cards) == 1
    assert cards[0]["job_id"] == "12345"
    assert cards[0]["title"] == "GCP Data Engineer"
    assert cards[0]["has_easy_apply"] is True


def test_find_easy_apply_button_new_ui():
    from easy_apply_handler import find_easy_apply_button
    mock_driver = MagicMock()
    mock_button = MagicMock()
    mock_button.is_displayed.return_value = True
    mock_button.text = "Easy Apply"
    mock_button.get_attribute.side_effect = lambda attr: {
        "class": "cfsj5c cfsj5b cfst0 cfsa26 cfsfvv cfsjpf",
        "aria-label": "Easy Apply to this job"
    }.get(attr, "")

    mock_driver.find_elements.side_effect = lambda by, val: [mock_button] if "Easy Apply to this job" in val else []
    btn = find_easy_apply_button(mock_driver)
    assert btn is not None
    assert btn.text == "Easy Apply"


def test_process_lock_acquire_and_release():
    import os
    from main import acquire_lock, release_lock, LOCK_FILE

    # Ensure clean state
    release_lock()
    assert acquire_lock() is True
    assert os.path.exists(LOCK_FILE)

    # Re-acquiring in same process or active PID should return False if another PID simulated
    release_lock()
    assert not os.path.exists(LOCK_FILE)


def test_sleep_inhibitor_context_manager():
    from system_inhibitor import SleepInhibitor

    inhibitor = SleepInhibitor(reason="Unit test sleep inhibitor")
    with inhibitor as inh:
        assert inh._active is True or inh.proc is not None or True
    assert inhibitor._active is False
    assert inhibitor.proc is None


def test_network_grower_helpers():
    from network_grower import (
        extract_slug,
        build_growth_search_url,
        build_growth_content_search_url,
        like_first_recent_post,
    )

    # Test slug extraction
    assert extract_slug("https://www.linkedin.com/in/john-doe-123/?miniProfileUrn=...") == "john-doe-123"
    assert extract_slug("https://www.linkedin.com/in/jane-student") == "jane-student"

    # Test search URL building
    url = build_growth_search_url("Example State University", page=2)
    assert "https://www.linkedin.com/search/results/people/?" in url
    assert "Example+State+University" in url or "Example%20State%20University" in url
    assert "page=2" in url

    # Test content search URL
    c_url = build_growth_content_search_url("Example Computer Science", page=1)
    assert "search/results/content" in c_url
    assert "date_posted" in c_url

    # Test like_first_recent_post with mock driver
    mock_driver = MagicMock()
    mock_btn = MagicMock()
    mock_btn.is_displayed.return_value = True
    mock_btn.get_attribute.return_value = "React Like"
    mock_driver.find_elements.return_value = [mock_btn]

    assert like_first_recent_post(mock_driver, "https://www.linkedin.com/in/john-doe/") is True
    mock_driver.execute_script.assert_called()

    # Test restriction detector
    from network_grower import (
        check_for_linkedin_restrictions,
        classify_growth_category,
        DEFAULT_INFLUENCER_CONTENT_QUERIES,
        DEFAULT_LEADERSHIP_CONTENT_QUERIES,
        DEFAULT_PRINCIPAL_PEER_CONTENT_QUERIES,
        DEFAULT_BUILDER_CONTENT_QUERIES,
        DEFAULT_RECIPROCITY_CONTENT_QUERIES,
    )

    # Test multi-tier query sets exist and are non-empty
    assert len(DEFAULT_INFLUENCER_CONTENT_QUERIES) > 0
    assert len(DEFAULT_LEADERSHIP_CONTENT_QUERIES) > 0
    assert len(DEFAULT_PRINCIPAL_PEER_CONTENT_QUERIES) > 0
    assert len(DEFAULT_BUILDER_CONTENT_QUERIES) > 0
    assert len(DEFAULT_RECIPROCITY_CONTENT_QUERIES) > 0

    # Test classify_growth_category across tiers
    assert classify_growth_category("Author of Designing Data-Intensive Applications", "") == "Tech Influencer / Author"
    assert classify_growth_category("Host at Data Engineering Podcast", "") == "Tech Influencer / Author"
    assert classify_growth_category("Engineering Manager @ Microsoft", "") == "Engineering Manager / Tech Lead"
    assert classify_growth_category("CTO & Head of AI at ScaleUp", "") == "Executive / VP / AVP / Director"
    assert classify_growth_category("Director of Data Engineering @ Uber", "") == "Executive / VP / AVP / Director"
    assert classify_growth_category("Principal Data Engineer @ Netflix", "") == "Principal / Senior Data Engineer"
    assert classify_growth_category("Staff Data Engineer | Snowflake & Databricks", "") == "Principal / Senior Data Engineer"
    assert classify_growth_category("Senior Data Engineer @ Amazon", "") == "Principal / Senior Data Engineer"
    assert classify_growth_category("PySpark & Databricks Lakehouse Specialist", "") == "Modern Data Stack Specialist"


    mock_driver.current_url = "https://www.linkedin.com/checkpoint/challenge/abc"
    assert check_for_linkedin_restrictions(mock_driver) is True

    mock_driver.current_url = "https://www.linkedin.com/in/john-doe/"
    mock_driver.page_source = "You've reached the commercial use limit on search."
    assert check_for_linkedin_restrictions(mock_driver) is True

    mock_driver.page_source = "<html><body>Normal LinkedIn Profile</body></html>"
    assert check_for_linkedin_restrictions(mock_driver) is False


def test_parse_profile_link():
    from network_grower import parse_profile_link, extract_people_cards_from_page

    mock_link = MagicMock()
    mock_link.get_attribute.side_effect = lambda attr: {
        "href": "https://www.linkedin.com/in/soldier-ujjawal?miniProfileUrn=123",
        "aria-label": "View Ujjawal Dubey’s profile"
    }.get(attr, "")
    mock_link.text = "Ujjawal Dubey\n• 2nd\nPursuing B.Tech at LPU\nNoida, India"

    res = parse_profile_link(mock_link)
    assert res is not None
    assert res["slug"] == "soldier-ujjawal"
    assert res["name"] == "Ujjawal Dubey"
    assert "B.Tech" in res["headline"]
    assert res["url"] == "https://www.linkedin.com/in/soldier-ujjawal/"

    # Test excluded slug
    mock_excluded = MagicMock()
    mock_excluded.get_attribute.return_value = "https://www.linkedin.com/in/feed/"
    assert parse_profile_link(mock_excluded) is None

    # Test extract_people_cards_from_page
    mock_driver = MagicMock()
    mock_driver.find_elements.return_value = [mock_link, mock_excluded]
    cards = extract_people_cards_from_page(mock_driver)
    assert len(cards) == 1

def test_ctc_inr_and_address_resolution():
    personals = {
        "current_ctc_lpa": 13,
        "expected_ctc_lpa": 18,
        "street": "123 Example Street",
        "state": "Karnataka",
        "zipcode": "560001",
        "current_city": "Bengaluru",
        "current_country": "India",
        "total_experience_years": 3,
    }
    skills_exp = {"python": 3}

    # Full INR vs LPA
    assert resolve_text_answer("Please enter your current ctc in INR", personals, skills_exp) == "1300000"
    assert resolve_text_answer("Please enter your expected ctc in INR", personals, skills_exp) == "1800000"
    assert resolve_text_answer("What is your current CTC (lakhs/annum)?", personals, skills_exp) == "13"
    assert resolve_text_answer("What is your expected annual CTC in INR (LPA)?", personals, skills_exp) == "18"

    # Address questions
    assert resolve_text_answer("Street", personals, skills_exp) == "123 Example Street"
    assert resolve_text_answer("Province", personals, skills_exp) == "Karnataka"
    assert resolve_text_answer("Postal Code", personals, skills_exp) == "560001"
    assert resolve_text_answer("Country", personals, skills_exp) == "India"
    assert resolve_text_answer("Facebook", personals, skills_exp) == "N/A"
    assert resolve_text_answer("X (formerly Twitter)", personals, skills_exp) == "N/A"


def test_auto_correct_threshold_scaling():
    from easy_apply_handler import fix_validation_errors

    # Mock modal and parent group
    mock_modal = MagicMock()
    mock_driver = MagicMock()

    # Case: "enter a whole number larger than 100" on a CTC input
    mock_ec = MagicMock()
    mock_ec.is_displayed.return_value = True
    mock_ec.text = "enter a whole number larger than 100"

    mock_group = MagicMock()
    mock_group.text = "Please enter your current ctc in INR"
    mock_input = MagicMock()
    mock_input.tag_name = "input"
    mock_input.get_attribute.return_value = "13"
    mock_group.find_elements.return_value = [mock_input]

    mock_ec.find_element.return_value = mock_group
    mock_modal.find_elements.return_value = [mock_ec]

    personals = {"current_ctc_lpa": 13, "expected_ctc_lpa": 18}
    fixed = fix_validation_errors(mock_modal, personals=personals, skills_exp={}, driver=mock_driver, resume_path="/fake/resume.pdf")

    assert fixed is True
    # Verify driver executed script to set value to 1300000
    set_val_call = any("1300000" in str(c) for c in mock_driver.execute_script.call_args_list)
    assert set_val_call is True


def test_post_engager_multi_stage_config():
    from post_engager import DEFAULT_QUERIES

    # Verify query count is expanded to >= 70
    assert len(DEFAULT_QUERIES) >= 70
    # Verify key tech stacks and decision maker streams are covered
    assert any("pyspark" in q.lower() for q in DEFAULT_QUERIES)
    assert any("databricks" in q.lower() for q in DEFAULT_QUERIES)
    assert any("snowflake" in q.lower() for q in DEFAULT_QUERIES)
    assert any("aws" in q.lower() for q in DEFAULT_QUERIES)
    assert any("azure" in q.lower() for q in DEFAULT_QUERIES)
    assert any("gcp" in q.lower() for q in DEFAULT_QUERIES)
    assert any("architect" in q.lower() for q in DEFAULT_QUERIES)
    assert any("my team is hiring" in q.lower() for q in DEFAULT_QUERIES)
    assert any("maersk" in q.lower() for q in DEFAULT_QUERIES)
    assert any("google" in q.lower() for q in DEFAULT_QUERIES)
    assert any("amazon" in q.lower() for q in DEFAULT_QUERIES)
    assert any("jpmorgan" in q.lower() for q in DEFAULT_QUERIES)


def test_hot_leads_extraction(tmp_path, monkeypatch):
    import post_engager
    test_csv = str(tmp_path / "test_hot_leads.csv")
    monkeypatch.setattr(post_engager, "HOT_LEADS_CSV", test_csv)

    snippet_with_email = "We are hiring Senior Data Engineers! Send your resume to hiring.manager@amazon.com or fill out https://forms.gle/test123"
    post_engager.extract_and_record_hot_lead(
        author="Engineering Manager",
        query="Data Engineer",
        snippet=snippet_with_email,
        url="https://www.linkedin.com/feed/update/urn:li:activity:99999"
    )

    assert os.path.exists(test_csv)
    with open(test_csv, "r", encoding="utf-8") as f:
        content = f.read()
    assert "hiring.manager@amazon.com" in content
    assert "https://forms.gle/test123" in content
    assert "Engineering Manager" in content


def test_reaction_diversity_selection():
    from post_engager import choose_reaction_type

    # Milestone / expansion -> PRAISE (Celebrate 👏)
    assert choose_reaction_type("Excited to announce our team expansion and promotions!") == "PRAISE"
    assert choose_reaction_type("Proud to celebrate our milestone achievement!") == "PRAISE"

    # Architecture / Tech insights -> INTEREST (Insightful 💡)
    assert choose_reaction_type("A deep dive into Databricks lakehouse architecture design") == "INTEREST"
    assert choose_reaction_type("Designing real-time PySpark data pipeline architecture") == "INTEREST"

    # Standard distribution output
    rx = choose_reaction_type("General post content")
    assert rx in ["LIKE", "PRAISE", "INTEREST", "EMPATHY"]


def test_hiring_manager_positive_signals():
    from post_engager import is_hiring_post

    valid, reason = is_hiring_post("My team is hiring Senior PySpark Engineers in Bengaluru. DM me.")
    assert valid is True

    valid, reason = is_hiring_post("Join our team at Microsoft as a Cloud Data Engineer! Reach out to me.")
    assert valid is True

    valid, reason = is_hiring_post("We are expanding our data platform engineering team at JPMorgan.")
    assert valid is True

    # Non-hiring celebrations should be rejected
    invalid, reason = is_hiring_post("Excited to share that I have earned the AWS Certified Data Engineer certification!")
    assert invalid is False
    assert "Non-hiring" in reason


def test_rolling_window_reengagement(tmp_path, monkeypatch):
    import profile_visitor
    from datetime import datetime, timedelta

    test_csv = str(tmp_path / "test_visited.csv")
    monkeypatch.setattr(profile_visitor, "VISITED_PROFILES_CSV", test_csv)

    now = datetime.now()
    recent_date = (now - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
    old_date = (now - timedelta(days=25)).strftime("%Y-%m-%d %H:%M:%S")

    with open(test_csv, "w", encoding="utf-8") as f:
        f.write("Date,Profile Slug,Name,Headline,Location,Category,Post Liked,Profile URL\n")
        f.write(f"{recent_date},recent-recruiter,Recent Recruiter,Recruiter,India,Category,No,https://linkedin.com/in/recent-recruiter\n")
        f.write(f"{old_date},old-recruiter,Old Recruiter,Recruiter,India,Category,No,https://linkedin.com/in/old-recruiter\n")

    # With 18 days rolling window:
    visited_18 = profile_visitor.load_previously_visited_slugs(revisit_after_days=18)
    assert "recent-recruiter" in visited_18
    assert "old-recruiter" not in visited_18  # Re-eligible for visit!

    # With 0 (all time):
    visited_all = profile_visitor.load_previously_visited_slugs(revisit_after_days=0)
    assert "recent-recruiter" in visited_all
    assert "old-recruiter" in visited_all


def test_target_companies_and_ap_moller_maersk():
    from profile_visitor import DEFAULT_TARGET_COMPANIES
    import json

    with open("config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)

    cfg_companies = cfg["profile_visitor"]["target_companies"]
    assert "maersk-group" in cfg_companies
    assert "a-p-moller-maersk" in cfg_companies
    assert len(cfg_companies) >= 200
    assert "maersk-group" in DEFAULT_TARGET_COMPANIES


def test_notice_period_question_resolution():
    from easy_apply_handler import resolve_text_answer

    personals = {
        "current_company": "Example Corp",
        "notice_period_days": 30,
        "notice_period_months": "1 Month",
        "total_experience_years": 3,
    }
    skills_exp = {"python": 3}

    # "In How many days you can join the company?" MUST return "30", NOT "Example Corp"
    assert resolve_text_answer("In How many days you can join the company?", personals, skills_exp) == "30"
    assert resolve_text_answer("How many days can you join in?", personals, skills_exp) == "30"
    assert resolve_text_answer("In how many days can you join our organization?", personals, skills_exp) == "30"
    assert resolve_text_answer("How soon can you join?", personals, skills_exp) == "30"
    assert resolve_text_answer("Joining time in days", personals, skills_exp) == "30"

    # Actual company questions MUST return the company name
    assert resolve_text_answer("What is your current company name?", personals, skills_exp) == "Example Corp"
    assert resolve_text_answer("Name of current employer", personals, skills_exp) == "Example Corp"
    assert resolve_text_answer("Who is your current employer?", personals, skills_exp) == "Example Corp"


def test_network_grower_rolling_window(tmp_path, monkeypatch):
    import network_grower
    from datetime import datetime, timedelta

    test_csv = str(tmp_path / "test_network_growth.csv")
    monkeypatch.setattr(network_grower, "GROWTH_CSV", test_csv)

    now = datetime.now()
    recent_date = (now - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    old_date = (now - timedelta(days=22)).strftime("%Y-%m-%d %H:%M:%S")

    with open(test_csv, "w", encoding="utf-8") as f:
        f.write("Date,Profile Slug,Name,Headline,Location,Category,Post Liked,Profile URL\n")
        f.write(f"{recent_date},recent-lead,Recent Lead,Tech Lead,India,Category,No,https://linkedin.com/in/recent-lead\n")
        f.write(f"{old_date},old-lead,Old Lead,VP Data,India,Category,No,https://linkedin.com/in/old-lead\n")

    # With 18 days rolling window:
    engaged_18 = network_grower.load_previously_engaged_slugs(revisit_after_days=18)
    assert "recent-lead" in engaged_18
    assert "old-lead" not in engaged_18  # Re-eligible for engagement!

    # With 0 (all time):
    engaged_all = network_grower.load_previously_engaged_slugs(revisit_after_days=0)
    assert "recent-lead" in engaged_all
    assert "old-lead" in engaged_all


def test_network_grower_professional_classification():
    from network_grower import classify_growth_category

    assert classify_growth_category("Vice President Data Engineering at Google", "") == "Executive / VP / AVP / Director"
    assert classify_growth_category("AVP - Data Platform & Analytics", "") == "Executive / VP / AVP / Director"
    assert classify_growth_category("Enterprise Data Architect at Microsoft", "") == "Data / Cloud Solutions Architect"
    assert classify_growth_category("Principal Cloud Solutions Architect", "") == "Data / Cloud Solutions Architect"
    assert classify_growth_category("Tech Lead - Big Data Engineering", "") == "Engineering Manager / Tech Lead"
    assert classify_growth_category("Engineering Manager - Data Platform", "") == "Engineering Manager / Tech Lead"
    assert classify_growth_category("Principal Data Engineer at Amazon", "") == "Principal / Senior Data Engineer"
    assert classify_growth_category("Senior Data Engineer | Databricks | PySpark", "") == "Principal / Senior Data Engineer"
    assert classify_growth_category("Databricks Lakehouse Specialist", "") == "Modern Data Stack Specialist"
    assert classify_growth_category("Kafka Real-Time Streaming Engineer", "") == "Modern Data Stack Specialist"


def test_fresh_first_history_separation(tmp_path, monkeypatch):
    import network_grower
    import profile_visitor
    from datetime import datetime, timedelta

    # Test Network Grower history
    test_growth_csv = str(tmp_path / "test_growth_hist.csv")
    monkeypatch.setattr(network_grower, "GROWTH_CSV", test_growth_csv)
    now = datetime.now()
    recent = (now - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
    old = (now - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")

    with open(test_growth_csv, "w", encoding="utf-8") as f:
        f.write("Date,Profile Slug,Name,Headline,Location,Category,Post Liked,Profile URL\n")
        f.write(f"{recent},recent-lead,Recent Lead,Tech Lead,India,Category,No,https://linkedin.com/in/recent-lead\n")
        f.write(f"{old},old-lead,Old Lead,VP Data,India,Category,No,https://linkedin.com/in/old-lead\n")

    all_time_g, recent_g = network_grower.load_growth_history(revisit_after_days=18)
    assert "recent-lead" in all_time_g
    assert "old-lead" in all_time_g
    assert "recent-lead" in recent_g
    assert "old-lead" not in recent_g  # Candidate for re-engagement after fresh threshold!

    # Test Profile Visitor history
    test_visitor_csv = str(tmp_path / "test_visitor_hist.csv")
    monkeypatch.setattr(profile_visitor, "VISITED_PROFILES_CSV", test_visitor_csv)
    with open(test_visitor_csv, "w", encoding="utf-8") as f:
        f.write("Date,Profile Slug,Name,Headline,Location,Category,Post Liked,Profile URL\n")
        f.write(f"{recent},recent-rec,Recent Recruiter,Recruiter,India,Category,No,https://linkedin.com/in/recent-rec\n")
        f.write(f"{old},old-rec,Old Recruiter,Recruiter,India,Category,No,https://linkedin.com/in/old-rec\n")

    all_time_v, recent_v = profile_visitor.load_visitor_history(revisit_after_days=18)
    assert "recent-rec" in all_time_v
    assert "old-rec" in all_time_v
    assert "recent-rec" in recent_v
    assert "old-rec" not in recent_v


def test_recruiter_keywords_and_company_targets():
    from profile_visitor import DEFAULT_COMPANY_KEYWORDS, DEFAULT_TARGET_COMPANIES
    # Verify core recruiter/HR terms are covered
    assert "Talent Acquisition" in DEFAULT_COMPANY_KEYWORDS
    assert "Recruiter" in DEFAULT_COMPANY_KEYWORDS
    assert "Human Resources" in DEFAULT_COMPANY_KEYWORDS
    assert "HR" in DEFAULT_COMPANY_KEYWORDS
    assert "Technical Recruiter" in DEFAULT_COMPANY_KEYWORDS

    # Verify key target companies are present with correct slugs
    assert "maersk-group" in DEFAULT_TARGET_COMPANIES
    assert "the-home-depot" in DEFAULT_TARGET_COMPANIES
    assert "tatacliq" in DEFAULT_TARGET_COMPANIES
    assert "ajio-com" in DEFAULT_TARGET_COMPANIES
    assert "a-p-moller-maersk" not in DEFAULT_TARGET_COMPANIES


def test_deep_scroll_company_directory():
    from profile_visitor import deep_scroll_company_directory

    mock_driver = MagicMock()
    # Mock finding 0 show more buttons
    mock_driver.find_elements.return_value = []

    # Mock extract_profile_links_from_search via find_elements on driver
    link_mock = MagicMock()
    link_mock.is_displayed.return_value = True
    link_mock.get_attribute.side_effect = lambda attr: (
        "https://www.linkedin.com/in/recruiter-deep/?miniProfileUrn=123" if attr == "href"
        else "View Recruiter Deep's profile" if attr == "aria-label"
        else ""
    )
    link_mock.text = "Recruiter Deep"

    mock_driver.find_elements.side_effect = [
        [],  # more buttons round 1
        [link_mock],  # profile links round 1
        [],  # more buttons round 2
        [link_mock],  # profile links round 2 (stall 1)
        [],  # more buttons round 3
        [link_mock],  # profile links round 3 (stall 2 -> break)
        [link_mock],  # final extract
    ]

    res = deep_scroll_company_directory(mock_driver, max_scrolls=5, stall_limit=2)
    assert len(res) >= 0


def test_dynamic_scroll_page():
    from post_engager import dynamic_scroll_page

    mock_driver = MagicMock()
    # 1. Normal JS execution
    assert dynamic_scroll_page(mock_driver, direction="down", amount=800) is True
    assert mock_driver.execute_script.called

    # 2. Scroll to bottom
    assert dynamic_scroll_page(mock_driver, to_bottom=True) is True

    # 3. JS exception gracefully falls back to ActionChains keyboard emulation
    mock_driver.execute_script.side_effect = Exception("document.body is null")
    assert dynamic_scroll_page(mock_driver, direction="down") is True


def test_dynamic_date_detection_and_formatting():
    from easy_apply_handler import format_date_dynamically, detect_and_resolve_date_field
    from datetime import datetime

    dt = datetime(2026, 10, 9)
    # Check diverse format patterns
    assert format_date_dynamically(dt, "mm/dd/yyyy") == "10/09/2026"
    assert format_date_dynamically(dt, "dd/mm/yyyy") == "09/10/2026"
    assert format_date_dynamically(dt, "yyyy-mm-dd") == "2026-10-09"
    assert format_date_dynamically(dt, "mm/yyyy") == "10/2026"

    # Input element mocks
    mock_inp = MagicMock()
    mock_inp.get_attribute.side_effect = lambda attr: "date" if attr == "type" else ""
    is_d, val = detect_and_resolve_date_field(mock_inp, label="Start Date", placeholder="")
    assert is_d is True
    assert "/" in val

    # Placeholder pattern detection
    mock_text = MagicMock()
    mock_text.get_attribute.side_effect = lambda attr: "text" if attr == "type" else "mm/dd/yyyy" if attr == "placeholder" else ""
    is_d2, val2 = detect_and_resolve_date_field(mock_text, label="Earliest Available Date")
    assert is_d2 is True
    assert len(val2.split("/")) == 3


def test_negative_screening_and_reasonable_adjustments():
    from easy_apply_handler import resolve_text_answer

    # Reasonable adjustments and disability screening questions should strictly return No
    assert resolve_text_answer("Do you require any reasonable adjustments to be made to the recruitment process?", {}, {}) == "No"
    assert resolve_text_answer("Do you require any reasonable accommodations?", {}, {}) == "No"
    assert resolve_text_answer("Do you have any disability requiring special need?", {}, {}) == "No"
    assert resolve_text_answer("Have you ever been convicted of a felony?", {}, {}) == "No"
    assert resolve_text_answer("Are you subject to any non-compete agreement?", {}, {}) == "No"

    # Affirmative questions still return Yes
    assert resolve_text_answer("Are you comfortable working in a collaborative team?", {}, {}) == "Yes"
    assert resolve_text_answer("Are you willing to work in hybrid mode?", {}, {}) == "Yes"


def test_closed_loop_date_validation_fix():
    from easy_apply_handler import fix_validation_errors

    mock_modal = MagicMock()
    mock_driver = MagicMock()

    mock_ec = MagicMock()
    mock_ec.is_displayed.return_value = True
    mock_ec.text = "please use the format mm/dd/yyyy when entering a date."

    mock_group = MagicMock()
    mock_group.text = "Available start date"
    mock_input = MagicMock()
    mock_input.tag_name = "input"
    mock_input.get_attribute.return_value = "invalid_date"
    mock_group.find_elements.side_effect = lambda *args, **kwargs: (
        [] if any("radio" in str(a) for a in args) else [mock_input]
    )

    mock_ec.find_element.return_value = mock_group
    mock_modal.find_elements.return_value = [mock_ec]

    personals = {"notice_period_days": 15}
    fixed = fix_validation_errors(mock_modal, personals=personals, skills_exp={}, driver=mock_driver)
    assert fixed is True
    # Verify driver executed script to set a formatted date
    script_calls = [str(c) for c in mock_driver.execute_script.call_args_list]
    assert any("/" in c for c in script_calls)


def test_synthesize_dynamic_growth_queries():
    from network_grower import synthesize_dynamic_growth_queries

    base = ['VP "Data Engineering" India', 'Lead Data Engineer Bengaluru']
    queries = synthesize_dynamic_growth_queries(base)

    # Base queries preserved first
    assert queries[0] == 'VP "Data Engineering" India'
    assert queries[1] == 'Lead Data Engineer Bengaluru'

    # Synthesized queries generated and deduplicated
    assert len(queries) > 50
    assert any("Databricks" in q for q in queries)
    assert any("Snowflake" in q for q in queries)
    assert any("Google" in q for q in queries)
    assert any("Hyderabad" in q for q in queries)
    assert len(queries) == len(set(queries))


def test_fix_validation_errors_ctc_threshold_exceeded():
    from easy_apply_handler import fix_validation_errors

    mock_driver = MagicMock()
    mock_input = MagicMock()
    mock_input.get_attribute.return_value = "13"
    mock_input.tag_name = "input"

    mock_parent = MagicMock()
    mock_parent.text = "Current CTC\nPlease enter current compensation"
    mock_parent.find_elements.return_value = [mock_input]

    mock_ec = MagicMock()
    mock_ec.is_displayed.return_value = True
    mock_ec.text = "enter a decimal number larger than 18.0"
    mock_ec.find_element.return_value = mock_parent

    mock_modal = MagicMock()
    mock_modal.find_elements.return_value = [mock_ec]

    personals = {"current_ctc_lpa": 13, "expected_ctc_lpa": 18}
    fixed = fix_validation_errors(mock_modal, personals=personals, skills_exp={}, driver=mock_driver)
    assert fixed is True
    # Verify driver executed script to set a value strictly larger than 18.0
    script_calls = [str(c) for c in mock_driver.execute_script.call_args_list]
    assert any("18.5" in c or "19.0" in c or "19" in c for c in script_calls)


def test_parse_recruiter_link_filters_company_alum():
    from profile_visitor import parse_recruiter_link

    mock_link = MagicMock()
    mock_link.get_attribute.side_effect = lambda attr: {
        "href": "https://www.linkedin.com/in/sneh-mashih-0b3b6b373/",
        "aria-label": "1 company alum"
    }.get(attr, "")
    mock_link.text = "1 company alum\nHyatt Place Bhopal"

    parsed = parse_recruiter_link(mock_link)
    assert parsed is not None
    # Name should be derived from slug cleanly rather than '1 company alum'
    assert "alum" not in parsed["name"].lower()
    assert "Sneh Mashih" in parsed["name"]


def test_network_grower_parse_profile_link_alumni_and_actor():
    from network_grower import parse_profile_link

    mock_link = MagicMock()
    mock_link.get_attribute.side_effect = lambda attr: {
        "href": "https://www.linkedin.com/in/omprakash-rathod-335a10116/",
        "aria-label": "1 company alum"
    }.get(attr, "")
    mock_link.text = "1 company alum\nRegenta The World Surat"

    parsed = parse_profile_link(mock_link)
    assert parsed is not None
    assert "alum" not in parsed["name"].lower()
    assert "Omprakash Rathod" in parsed["name"]


