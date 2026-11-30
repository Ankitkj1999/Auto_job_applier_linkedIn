#!/usr/bin/env python3
"""
First-run interactive setup wizard for LinkedIn Auto Applier.
Generates config.json from config.example.json without requiring manual JSON editing.
"""

import os
import json
import copy
from typing import Callable, Optional

from resume_resolver import resolve_resume_path

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
DEFAULT_EXAMPLE_PATH = os.path.join(BASE_DIR, "config.example.json")


def _parse_csv_list(raw: str, fallback: list[str]) -> list[str]:
    """Splits a comma-separated string into non-empty stripped items, or returns fallback."""
    items = [item.strip() for item in (raw or "").split(",") if item.strip()]
    return items if items else list(fallback)


def _parse_float(raw: str, fallback: float) -> float:
    """Parses a numeric string safely, returning fallback on blank or invalid input."""
    text = (raw or "").strip()
    if not text:
        return fallback
    try:
        return float(text)
    except ValueError:
        return fallback


def _parse_int(raw: str, fallback: int) -> int:
    """Parses an integer string safely, returning fallback on blank or invalid input."""
    text = (raw or "").strip()
    if not text:
        return fallback
    try:
        return int(round(float(text)))
    except ValueError:
        return fallback


def build_user_config(example_config: dict, answers: dict) -> dict:
    """
    Merges user-supplied wizard answers into a deep copy of config.example.json.
    Blank answers preserve template defaults cleanly.
    """
    cfg = copy.deepcopy(example_config)
    personals = cfg.setdefault("personals", {})
    search = cfg.setdefault("search", {})

    full_name = str(answers.get("full_name", "") or "").strip()
    if full_name:
        parts = full_name.split()
        personals["full_name"] = full_name
        personals["first_name"] = parts[0]
        personals["last_name"] = " ".join(parts[1:]) if len(parts) > 1 else ""

    for key in ("email", "phone", "current_city", "current_country", "country_code", "current_designation", "linkedIn"):
        val = str(answers.get(key, "") or "").strip()
        if val:
            personals[key] = val

    if answers.get("total_experience_years") not in (None, ""):
        exp_val = _parse_float(str(answers["total_experience_years"]), float(personals.get("total_experience_years", 3.0)))
        personals["total_experience_years"] = exp_val
        search["min_experience"] = max(0, int(exp_val) - 2)
        search["max_experience"] = int(round(exp_val)) + 2

    if answers.get("notice_period_days") not in (None, ""):
        notice_days = _parse_int(str(answers["notice_period_days"]), int(personals.get("notice_period_days", 30)))
        personals["notice_period_days"] = notice_days
        if notice_days == 0:
            personals["notice_period_months"] = "Immediate"
        elif notice_days <= 31:
            personals["notice_period_months"] = "1 Month"
        else:
            months = max(1, round(notice_days / 30))
            personals["notice_period_months"] = f"{months} Months"

    if answers.get("current_ctc_lpa") not in (None, ""):
        personals["current_ctc_lpa"] = _parse_float(str(answers["current_ctc_lpa"]), float(personals.get("current_ctc_lpa", 0)))
    if answers.get("expected_ctc_lpa") not in (None, ""):
        personals["expected_ctc_lpa"] = _parse_float(str(answers["expected_ctc_lpa"]), float(personals.get("expected_ctc_lpa", 0)))

    search_terms_raw = str(answers.get("search_terms", "") or "").strip()
    if search_terms_raw:
        terms = _parse_csv_list(search_terms_raw, search.get("search_terms", ["Software Engineer"]))
        search["search_terms"] = terms
        # Ensure mandatory title filter accepts the user's own search terms
        derived_mandatory = []
        for t in terms:
            t_low = t.lower().strip()
            if t_low and t_low not in derived_mandatory:
                derived_mandatory.append(t_low)
        for role_word in ("engineer", "developer", "analyst", "architect", "manager"):
            if any(role_word in t.lower() for t in terms) and role_word not in derived_mandatory:
                derived_mandatory.append(role_word)
        if derived_mandatory:
            search["title_mandatory_words"] = derived_mandatory

    locations_raw = str(answers.get("locations", "") or "").strip()
    if locations_raw:
        if ";" in locations_raw or "|" in locations_raw:
            locs = [item.strip() for item in locations_raw.replace("|", ";").split(";") if item.strip()]
        else:
            locs = [locations_raw]
        if locs:
            search["locations"] = locs
            # Derive broad fallback country from last comma-separated part if available
            broad = []
            for loc in locs:
                parts = [p.strip() for p in loc.split(",") if p.strip()]
                if len(parts) >= 2 and parts[-1] not in broad:
                    broad.append(parts[-1])
            if broad:
                search["fallback_locations"] = broad
                search["global_remote_locations"] = broad

    skills_raw = str(answers.get("skills", "") or "").strip()
    if skills_raw:
        default_yoe = int(round(float(personals.get("total_experience_years", 3))))
        skills_list = _parse_csv_list(skills_raw, [])
        if skills_list:
            cfg["skills_experience"] = {s.lower(): default_yoe for s in skills_list}

    resume_path = str(answers.get("default_resume_path", "") or "").strip()
    if resume_path:
        personals["default_resume_path"] = resume_path

    return cfg


def run_interactive_wizard(
    config_path: str = DEFAULT_CONFIG_PATH,
    example_path: str = DEFAULT_EXAMPLE_PATH,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> Optional[dict]:
    """
    Runs an interactive terminal wizard to create config.json from config.example.json.
    Returns the generated config dict, or None if cancelled/missing template.
    """
    if not os.path.isfile(example_path):
        output_fn(f"Error: Template file not found at {example_path}")
        return None

    with open(example_path, "r", encoding="utf-8") as f:
        example_cfg = json.load(f)

    output_fn("\n========================================================================")
    output_fn("   Welcome to LinkedIn Auto Applier — First-Time Setup")
    output_fn("   Press Enter on any prompt to keep the default value shown in [brackets].")
    output_fn("========================================================================\n")

    def ask(prompt_text: str, default: str = "") -> str:
        suffix = f" [{default}]" if default else ""
        resp = input_fn(f"{prompt_text}{suffix}: ").strip()
        return resp if resp else default

    p_def = example_cfg.get("personals", {})
    s_def = example_cfg.get("search", {})

    answers = {
        "full_name": ask("Your full name", p_def.get("full_name", "")),
        "email": ask("Email address", p_def.get("email", "")),
        "phone": ask("Phone number (digits only)", p_def.get("phone", "")),
        "current_city": ask("Current city", p_def.get("current_city", "")),
        "current_country": ask("Country", p_def.get("current_country", "India")),
        "country_code": ask("Phone country code", p_def.get("country_code", "+91")),
        "current_designation": ask("Current / target role title", p_def.get("current_designation", "Software Engineer")),
        "total_experience_years": ask("Total years of experience", str(p_def.get("total_experience_years", 3))),
        "notice_period_days": ask("Notice period in days (0 for immediate)", str(p_def.get("notice_period_days", 30))),
        "current_ctc_lpa": ask("Current annual CTC (LPA or local unit, optional)", str(p_def.get("current_ctc_lpa", 0))),
        "expected_ctc_lpa": ask("Expected annual CTC (LPA or local unit, optional)", str(p_def.get("expected_ctc_lpa", 0))),
        "search_terms": ask("Target job titles (comma-separated)", ", ".join(s_def.get("search_terms", []))),
        "locations": ask("Target locations (semicolon-separated if multiple)", "; ".join(s_def.get("locations", []))),
        "skills": ask("Top skills (comma-separated)", ", ".join(list(example_cfg.get("skills_experience", {}).keys())[:6])),
        "linkedIn": ask("LinkedIn profile URL (optional)", p_def.get("linkedIn", "")),
    }

    cfg = build_user_config(example_cfg, answers)

    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)

    output_fn(f"\n✓ Saved your configuration to {config_path}")
    detected_pdf = resolve_resume_path(cfg, base_dir=os.path.dirname(os.path.abspath(config_path)))
    if detected_pdf:
        output_fn(f"✓ Auto-detected resume PDF: {detected_pdf}")
    else:
        output_fn("ℹ️  Tip: Drop your resume .pdf into this folder (or resumes/) before applying.")
    output_fn("ℹ️  Note: You'll sign into LinkedIn manually in Chrome on your first run (session stays saved).\n")
    return cfg


if __name__ == "__main__":
    run_interactive_wizard()
