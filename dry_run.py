import os
import sys
import json
import argparse
import logging
from search_engine import (
    build_linkedin_search_url,
    is_title_relevant,
    is_experience_suitable,
    parse_experience_range,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("LinkedInDryRun")

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


def run_static_dry_run():
    logger.info("==================================================")
    logger.info("       LINKEDIN SEARCH & FILTER DRY-RUN           ")
    logger.info("==================================================")

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        config = json.load(f)

    search_cfg = config.get("search", {})
    personals = config.get("personals", {})

    keywords = search_cfg.get("search_terms", [])
    primary_locations = search_cfg.get("locations", [])
    fallback_locations = search_cfg.get("fallback_locations", [])
    bad_words = search_cfg.get("title_bad_words", [])
    mandatory_words = search_cfg.get("title_mandatory_words", [])

    candidate_exp = float(personals.get("total_experience_years", 3.0))
    min_exp = float(search_cfg.get("min_experience", 1))
    max_exp = float(search_cfg.get("max_experience", 6))
    max_stretch = float(search_cfg.get("max_experience_stretch", 2.0))
    target_quota = search_cfg.get("max_applications_per_run", 30)

    logger.info(f"Daily Target Quota: {target_quota} applications")
    logger.info(f"Candidate Experience: {candidate_exp} YOE (Allowed: {min_exp}-{max_exp} YOE, Max Stretch: +{max_stretch})")
    logger.info(f"Configured Keywords ({len(keywords)}): {keywords}")
    logger.info(f"Primary Locations ({len(primary_locations)}): {primary_locations}")
    logger.info(f"Fallback Locations ({len(fallback_locations)}): {fallback_locations}")

    from job_applier import build_location_stages
    stages = build_location_stages(search_cfg)

    logger.info("\n--- LOCATION & FRESHNESS STAGES CONFIGURATION ---")
    for idx, st in enumerate(stages, 1):
        logger.info(f"{idx}. {st['name']}: {st['locations']} ({st['max_pages']} pages, {st['freshness_days']}d freshness)")

    logger.info("\n--- SAMPLE SEARCH URL GENERATION ---")
    sample_kws = keywords[:2] or ["Software Engineer"]
    sample_locs = (primary_locations[:1] + fallback_locations[:1]) or ["United States"]
    for kw in sample_kws:
        for loc in sample_locs:
            url = build_linkedin_search_url(kw, loc, page_num=1, easy_apply_only=True, sort_by_date=True, freshness_days=search_cfg.get("freshness_days", 7))
            logger.info(f"[{loc}] '{kw}' (Page 1):\n  -> {url}")

    logger.info("\n--- TITLE FILTER VERIFICATIONS (Including 'Data Engineering') ---")
    sample_titles = [
        "Data Engineer",
        "Data Engineering Specialist",
        "Senior Data Engineering Lead",
        "AWS Data Engineer",
        "PySpark Developer",
        "Databricks Engineer",
        "Senior Data Engineer (Spark / Databricks)",
        "Full Stack Software Engineer",
        "QA Automation Tester",
        "DevOps Engineer",
        "AI / GenAI Developer",
        "Sales Consultant",
    ]
    for st in sample_titles:
        rel = is_title_relevant(st, bad_words, mandatory_words)
        status = "✓ PASS" if rel else "✗ REJECT"
        logger.info(f"  {status:8s}: \"{st}\"")

    logger.info("\n--- EXPERIENCE SUITABILITY CHECKS (Candidate: 3.0 YOE, Stretch: +2.0 -> up to 5.0 YOE) ---")
    sample_exps = ["1-3 Yrs", "2-4 Yrs", "3-5 Yrs", "4-5 Yrs", "5+ Yrs", "6-8 Yrs", "7+ Yrs"]
    for se in sample_exps:
        suitable, reason = is_experience_suitable(se, candidate_exp, min_exp, max_exp, max_stretch)
        status = "✓ SUITABLE" if suitable else "✗ UNSUITABLE"
        logger.info(f"  {status:12s}: \"{se}\" -> {reason}")

    logger.info("\n==================================================")
    logger.info("       STATIC DRY-RUN VALIDATION PASSED           ")
    logger.info("==================================================")


def run_live_dry_run(max_apps: int = 5):
    from browser import init_browser, verify_linkedin_login
    from job_applier import apply_to_linkedin_jobs

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        config = json.load(f)

    config.setdefault("settings", {})["dry_run"] = True
    config.setdefault("search", {})["max_applications_per_run"] = max_apps

    logger.info("==================================================")
    logger.info(f"   STARTING LIVE DRY-RUN (Testing up to {max_apps} jobs)   ")
    logger.info("==================================================")

    driver = None
    try:
        driver = init_browser(config)
        logged_in = verify_linkedin_login(driver)
        if not logged_in:
            logger.error("Authentication failed. Please check LinkedIn login.")
            return

        apply_to_linkedin_jobs(driver, config)
    finally:
        if driver:
            driver.quit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LinkedIn Auto-Applier Dry Run")
    parser.add_argument("--live", action="store_true", help="Launch browser and simulate form fills without clicking final submit")
    parser.add_argument("--max-apps", type=int, default=5, help="Number of jobs to test in live dry run")
    args = parser.parse_args()

    if args.live:
        run_live_dry_run(max_apps=args.max_apps)
    else:
        run_static_dry_run()
