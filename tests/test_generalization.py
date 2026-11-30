import json
import os
from unittest.mock import MagicMock

import easy_apply_handler as eah
import external_job_tracker as ejt
import job_applier
import main as bot_main
import resume_resolver
import setup_wizard
import tech_post_engager as tpe


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_config_example_valid_and_has_no_personal_pii():
    example_path = os.path.join(BASE_DIR, "config.example.json")
    assert os.path.isfile(example_path)

    with open(example_path, "r", encoding="utf-8") as f:
        raw = f.read()
    cfg = json.loads(raw)

    required_sections = [
        "personals",
        "search",
        "skills_experience",
        "engagement",
        "tech_engagement",
        "recruiter_lead_miner",
        "profile_visitor",
        "network_growth",
        "settings",
        "external_jobs",
        "safety_guardrails",
    ]
    for sec in required_sections:
        assert sec in cfg, f"Missing section '{sec}' in config.example.json"

    raw_low = raw.lower()
    for forbidden in ["ankit", "9667267972", "hmdpk5264c", "lemon tree", "lovely professional", "/home/ankit"]:
        assert forbidden not in raw_low, f"Personal PII '{forbidden}' leaked into config.example.json"


def test_gitignore_excludes_sensitive_local_files():
    gitignore_path = os.path.join(BASE_DIR, ".gitignore")
    with open(gitignore_path, "r", encoding="utf-8") as f:
        lines = {line.strip() for line in f if line.strip() and not line.strip().startswith("#")}

    for expected in ["config.json", "user_config.json", "linkedin_screening_qa_bank.json", "*.pdf", "*.csv", "*.log", ".bot.lock", "*.duckdb"]:
        assert expected in lines, f"Missing '{expected}' in .gitignore"


def test_resume_resolver_precedence(tmp_path):
    explicit_pdf = tmp_path / "custom_dir" / "Explicit.pdf"
    explicit_pdf.parent.mkdir()
    explicit_pdf.write_bytes(b"%PDF-1.4\n")

    root_pdf = tmp_path / "RootResume.pdf"
    root_pdf.write_bytes(b"%PDF-1.4\n")

    resumes_dir = tmp_path / "resumes"
    resumes_dir.mkdir()
    sub_pdf = resumes_dir / "SubResume.pdf"
    sub_pdf.write_bytes(b"%PDF-1.4\n")

    # 1. Explicit relative path wins
    cfg = {"personals": {"default_resume_path": "custom_dir/Explicit.pdf"}}
    assert resume_resolver.resolve_resume_path(cfg, base_dir=str(tmp_path)) == str(explicit_pdf)

    # 2. Missing explicit path falls back to project root *.pdf
    cfg_missing = {"personals": {"default_resume_path": "nonexistent/file.pdf"}}
    assert resume_resolver.resolve_resume_path(cfg_missing, base_dir=str(tmp_path)) == str(root_pdf)

    # 3. No root PDF falls back to resumes/*.pdf
    root_pdf.unlink()
    assert resume_resolver.resolve_resume_path({}, base_dir=str(tmp_path)) == str(sub_pdf)

    # 4. No PDFs anywhere returns None
    sub_pdf.unlink()
    explicit_pdf.unlink()
    assert resume_resolver.resolve_resume_path({}, base_dir=str(tmp_path)) is None


def test_setup_wizard_builds_portable_config(tmp_path):
    example_path = os.path.join(BASE_DIR, "config.example.json")
    with open(example_path, "r", encoding="utf-8") as f:
        example_cfg = json.load(f)

    answers = {
        "full_name": "Jane Doe",
        "email": "jane.doe@example.com",
        "phone": "5551234567",
        "current_city": "Austin",
        "current_country": "United States",
        "country_code": "+1",
        "current_designation": "Frontend Engineer",
        "total_experience_years": "5",
        "notice_period_days": "14",
        "current_ctc_lpa": "0",
        "expected_ctc_lpa": "0",
        "search_terms": "Frontend Engineer, React Developer",
        "locations": "Austin, Texas, United States",
        "skills": "TypeScript, React, CSS",
        "linkedIn": "https://www.linkedin.com/in/janedoe/",
    }
    cfg = setup_wizard.build_user_config(example_cfg, answers)

    assert cfg["personals"]["first_name"] == "Jane"
    assert cfg["personals"]["last_name"] == "Doe"
    assert cfg["personals"]["email"] == "jane.doe@example.com"
    assert cfg["personals"]["current_city"] == "Austin"
    assert cfg["personals"]["country_code"] == "+1"
    assert cfg["personals"]["notice_period_days"] == 14
    assert cfg["search"]["search_terms"] == ["Frontend Engineer", "React Developer"]
    assert cfg["search"]["locations"] == ["Austin, Texas, United States"]
    assert cfg["search"]["fallback_locations"] == ["United States"]
    assert "frontend engineer" in cfg["search"]["title_mandatory_words"]
    assert cfg["skills_experience"] == {"typescript": 5, "react": 5, "css": 5}

    # Interactive wizard writes valid config.json
    out_cfg = tmp_path / "config.json"
    responses = iter([""] * 20)
    written = setup_wizard.run_interactive_wizard(
        config_path=str(out_cfg),
        example_path=example_path,
        input_fn=lambda _: next(responses),
        output_fn=lambda _: None,
    )
    assert out_cfg.is_file()
    assert written["personals"]["full_name"] == example_cfg["personals"]["full_name"]


def test_resolve_text_answer_no_personal_leaks_and_generic_user():
    # Empty personals must never fall back to author's personal info
    for q in [
        "First name",
        "Last name",
        "Full name",
        "Email address",
        "Mobile phone number",
        "Current company",
        "PAN card number",
        "LinkedIn profile",
        "Website URL",
        "Which university did you graduate from?",
    ]:
        ans = eah.resolve_text_answer(q, {}, {})
        ans_low = ans.lower()
        for pii in ["ankit", "9667267972", "hmdpk", "lemon tree", "lovely professional"]:
            assert pii not in ans_low

    # Completely different persona works cleanly
    jane = {
        "first_name": "Jane",
        "last_name": "Doe",
        "full_name": "Jane Doe",
        "email": "jane@example.com",
        "phone": "5551234567",
        "current_city": "Austin",
        "current_country": "United States",
        "country_code": "+1",
        "current_company": "Acme Corp",
        "current_designation": "Frontend Engineer",
        "total_experience_years": 5,
        "notice_period_days": 14,
        "college_name": "MIT",
        "graduation_year": "2020",
        "linkedIn": "https://www.linkedin.com/in/janedoe/",
        "website": "https://janedoe.dev",
        "legally_authorized": "Yes",
        "require_visa": "No",
    }
    skills = {"typescript": 5, "react": 4, "postgresql": 3}

    assert eah.resolve_text_answer("First name", jane, skills) == "Jane"
    assert eah.resolve_text_answer("Phone country code", jane, skills) == "United States (+1)"
    assert eah.resolve_text_answer("Current employer", jane, skills) == "Acme Corp"
    assert eah.resolve_text_answer("University name", jane, skills) == "MIT"
    assert eah.resolve_text_answer("How many years of experience with TypeScript?", jane, skills) == "5"
    assert "Typescript" in eah.resolve_text_answer("What is your core skill set?", jane, skills)
    summary = eah.resolve_text_answer("Write a short summary about yourself", jane, skills)
    assert "Frontend Engineer" in summary
    assert "5+ years" in summary


def test_dropdown_country_code_and_grad_year_generic():
    jane = {
        "current_country": "United States",
        "country_code": "+1",
        "graduation_year": "2020",
        "highest_qualification": "Master",
        "education_stream": "Computer Engineering",
        "current_designation": "Frontend Engineer",
    }
    drv = MagicMock()

    # Phone country code picks +1, not +91
    opts = []
    for idx, txt in enumerate(["Select an option", "India (+91)", "United States (+1)"]):
        o = MagicMock()
        o.text = txt
        o.is_selected.return_value = False
        o.get_attribute.side_effect = lambda a, i=idx, t=txt: str(i) if a == "index" else (t if a == "value" else "")
        opts.append(o)

    sel = MagicMock()
    sel.is_displayed.return_value = True
    sel.tag_name = "select"
    sel.get_attribute.side_effect = lambda a: "phone_cc" if a == "id" else ""
    sel.first_selected_option = opts[0]
    sel.options = opts
    sel.find_elements.side_effect = lambda by, val: (
        [o for o in opts if f'"{o.text}"' in val or f"'{o.text}'" in val]
        if "normalize-space" in val
        else opts
    )

    lbl = MagicMock()
    lbl.text = "Phone country code"
    modal = MagicMock()
    modal.find_element.return_value = lbl
    modal.find_elements.return_value = [sel]

    eah.fill_dropdown_fields(modal, jane, {}, driver=drv)
    assert opts[2].click.called
    assert not opts[1].click.called


def test_job_applier_dynamic_stages_and_location_filter():
    us_search = {
        "locations": ["Austin, Texas, United States"],
        "fallback_locations": ["Seattle, Washington, United States", "United States"],
        "enable_global_remote_stage": True,
        "global_remote_locations": ["United States"],
    }
    stages = job_applier.build_location_stages(us_search)
    stage_names = [s["name"] for s in stages]
    assert "Stage 1: Primary Target Locations" in stage_names
    assert "Stage 2: Secondary Target Hubs" in stage_names
    assert "Stage 3: Broad Region Search" in stage_names
    # No hardcoded India / Delhi NCR leaked
    for st in stages:
        assert "India" not in st["locations"]
        assert "Delhi NCR" not in st["name"]

    assert job_applier.is_location_eligible_for_stage(
        "Stage 1: Primary Target Locations",
        "Austin, TX (On-site)",
        stage_locations=us_search["locations"],
        other_hub_locations=us_search["fallback_locations"],
    ) is True
    assert job_applier.is_location_eligible_for_stage(
        "Stage 1: Primary Target Locations",
        "Seattle, WA (On-site)",
        stage_locations=us_search["locations"],
        other_hub_locations=us_search["fallback_locations"],
    ) is False


def test_tech_comment_uses_configured_persona(monkeypatch):
    captured = {}

    class DummyResult:
        returncode = 0
        stdout = "How did you handle backpressure during the migration?"

    def fake_run(cmd, **kwargs):
        captured["prompt"] = cmd[-1]
        return DummyResult()

    monkeypatch.setattr(tpe.subprocess, "run", fake_run)
    comment = tpe.generate_tech_comment(
        author="Alice",
        headline="Staff Engineer",
        snippet="We tuned PostgreSQL vacuum settings for high write throughput.",
        topic="PostgreSQL",
        personals={
            "full_name": "Jane Doe",
            "current_designation": "Backend Engineer",
            "current_city": "Austin",
            "current_country": "United States",
            "total_experience_years": 4,
        },
        skills_exp={"go": 4, "postgresql": 4},
    )
    assert "backpressure" in comment
    assert "Jane Doe" in captured["prompt"]
    assert "Backend Engineer" in captured["prompt"]
    assert "Ankit" not in captured["prompt"]


def test_external_job_tracker_uses_config_locations():
    cfg = {
        "search": {
            "locations": ["Austin, Texas, United States"],
            "fallback_locations": ["Boston, Massachusetts, United States"],
        },
        "external_jobs": {
            "tier_1_companies": ["google"],
            "tier_2_companies": [],
            "priority_skills": ["python"],
        },
    }
    score_austin, _ = ejt.calculate_job_priority("Google", "Python Engineer", "Austin, TX", config=cfg)
    score_boston, _ = ejt.calculate_job_priority("Google", "Python Engineer", "Boston, MA", config=cfg)
    score_other, _ = ejt.calculate_job_priority("Google", "Python Engineer", "Miami, FL", config=cfg)
    assert score_austin > score_boston > score_other


def test_main_load_config_helpful_error_when_missing(tmp_path, monkeypatch):
    missing = tmp_path / "config.json"
    monkeypatch.setattr(bot_main, "CONFIG_FILE", str(missing))
    try:
        bot_main.load_config()
        assert False, "Expected FileNotFoundError"
    except FileNotFoundError as exc:
        msg = str(exc)
        assert "start.sh" in msg
        assert "config.example.json" in msg
