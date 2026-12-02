import os
import sys
import re
import csv
import time
import random
import logging
from datetime import datetime

# Real-time unbuffered stdout
if sys.stdout:
    sys.stdout.reconfigure(line_buffering=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("LinkedInBot")
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from browser import init_browser, verify_linkedin_login, safe_get
from search_engine import (
    build_linkedin_search_url,
    is_title_relevant,
    is_experience_suitable,
    parse_experience_range,
    extract_job_cards,
    extract_card_metadata,
)
from easy_apply_handler import find_easy_apply_button, solve_easy_apply_modal, dismiss_modal
from external_job_tracker import (
    record_external_job,
    load_external_job_ids,
    extract_external_apply_url,
    calculate_job_priority,
    get_external_job_stats,
)


def extract_and_record_job_hirer(driver: WebDriver, company: str = "", job_title: str = "", job_url: str = "", con=None) -> dict | None:
    """
    Extracts recruiter/hirer information from the active job details pane and saves them to DuckDB CRM.
    """
    try:
        from crm_db import upsert_person, record_interaction, extract_clean_slug
    except Exception as e:
        logger.debug(f"CRM DB import error: {e}")
        return None

    try:
        # Candidate containers for hirer info
        containers = driver.find_elements(
            By.XPATH,
            "//div[contains(@class, 'hirer-card__hirer-information')] | "
            "//div[contains(@class, 'hirer-card')] | "
            "//div[contains(@class, 'jobs-poster')] | "
            "//div[contains(@class, 'jobs-box--hirer')] | "
            "//div[@data-view-name='job-details-hirer'] | "
            "//section[contains(@class, 'hirer') or contains(@class, 'jobs-poster')] | "
            "//div[contains(@class, 'job-details-jobs-unified-top-card__hiring-team')]"
        )
        container = None
        for c in containers:
            if c.is_displayed():
                container = c
                break

        if not container:
            heading_matches = driver.find_elements(
                By.XPATH,
                "//*[contains(text(), 'Meet the hiring team') or contains(text(), 'Job poster') or contains(text(), 'Hiring team')]/ancestor::section | "
                "//*[contains(text(), 'Meet the hiring team') or contains(text(), 'Job poster') or contains(text(), 'Hiring team')]/ancestor::div[contains(@class, 'jobs-box')] | "
                "//*[contains(text(), 'Meet the hiring team') or contains(text(), 'Job poster') or contains(text(), 'Hiring team')]/following::a[contains(@href, '/in/') and not(contains(@href, '/overlay/'))][1]/ancestor::div[2]"
            )
            for h in heading_matches:
                if h.is_displayed():
                    container = h
                    break

        if not container:
            return None

        # Find the profile link
        hr_links = container.find_elements(By.XPATH, ".//a[contains(@href, '/in/') and not(contains(@href, '/overlay/'))]")
        if not hr_links:
            return None

        raw_hr_link = hr_links[0].get_attribute("href") or ""
        slug = extract_clean_slug(raw_hr_link)
        if not slug or slug in {"me", "unavailable"} or slug.startswith("unavailable"):
            return None
        hr_link = f"https://www.linkedin.com/in/{slug}/"

        # Extract name
        hr_name = ""
        name_elem = hr_links[0].find_elements(By.XPATH, ".//strong | .//span[contains(@class, 'name') or contains(@class, 'actor')]")
        if name_elem and name_elem[0].text.strip():
            hr_name = name_elem[0].text.strip()
        else:
            raw_text = hr_links[0].text.strip()
            hr_name = raw_text.split("\n")[0].strip() if raw_text else ""

        if not hr_name:
            hr_name = slug.replace("-", " ").title()

        # Extract headline / job title
        hr_headline = ""
        desc_elems = container.find_elements(
            By.XPATH,
            ".//div[contains(@class, 'subtitle') or contains(@class, 'title') or contains(@class, 'headline') or contains(@class, 'job-title')] | "
            ".//span[contains(@class, 'tvm__text') or contains(@class, 'low-emphasis') or contains(@class, 'sub-description')] | "
            ".//p"
        )
        for d in desc_elems:
            t = d.text.strip()
            if t and t != hr_name and not t.startswith("Meet the") and not t.startswith("Job poster") and len(t) < 150:
                hr_headline = t
                break

        upsert_person(
            con=con,
            slug=slug,
            name=hr_name,
            headline=hr_headline,
            company=company,
            position=hr_headline,
            profile_url=hr_link,
            relationship_status="JOB_HIRER",
            notes=f"Hirer for: {job_title} @ {company}"
        )
        record_interaction(
            con=con,
            slug=slug,
            interaction_type="DISCOVERED_HIRER",
            context_url=job_url,
            details=f"Job: {job_title} @ {company}"
        )
        record_job_hirer_csv(
            name=hr_name,
            headline=hr_headline,
            company=company,
            job_title=job_title,
            recruiter_url=hr_link,
            job_url=job_url,
        )
        logger.info(f"  ★ [CRM HIRER SAVED] {hr_name} ({hr_headline or 'Hiring Team'}) @ {company} | {hr_link} -> DuckDB")
        return {"slug": slug, "name": hr_name, "headline": hr_headline, "url": hr_link}
    except Exception as e:
        logger.debug(f"Job hirer extraction error: {e}")
        return None


APPLIED_JOBS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "applied_jobs.csv")
FAILED_JOBS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "failed_jobs.csv")
JOB_HIRERS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "job_hirers.csv")


def record_job_hirer_csv(
    name: str,
    headline: str,
    company: str,
    job_title: str,
    recruiter_url: str,
    job_url: str,
) -> None:
    """Persists extracted recruiter URLs from job cards to job_hirers.csv without visiting their profiles."""
    if not recruiter_url:
        return
    file_exists = os.path.isfile(JOB_HIRERS_CSV)
    try:
        with open(JOB_HIRERS_CSV, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["Date", "Name", "Headline", "Company", "Job Title", "Recruiter URL", "Job URL"])
            writer.writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                name,
                headline,
                company,
                job_title,
                recruiter_url,
                job_url,
            ])
    except Exception as e:
        logger.debug(f"Failed to record job hirer CSV: {e}")


def load_failed_job_ids(cooldown_days: int = 7) -> set:
    """Loads recently failed/discarded job IDs/URLs within cooldown_days to prevent repeated 2-minute retries."""
    if not os.path.isfile(FAILED_JOBS_CSV):
        return set()
    failed = set()
    now = datetime.now()
    try:
        with open(FAILED_JOBS_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                dt_str = (row.get("Date") or "").strip()
                if dt_str and cooldown_days > 0:
                    try:
                        dt = datetime.strptime(dt_str[:19], "%Y-%m-%d %H:%M:%S")
                        if (now - dt).days >= cooldown_days:
                            continue
                    except Exception:
                        pass
                jid = (row.get("Job ID") or "").strip()
                jurl = (row.get("Job URL") or "").strip()
                if jid:
                    failed.add(jid)
                if jurl:
                    failed.add(jurl)
    except Exception as e:
        logger.debug(f"Could not read failed_jobs.csv: {e}")
    return failed


def record_failed_job(job_id: str, title: str, company: str, location: str, job_url: str, reason: str = "Modal Incomplete") -> None:
    """Persists failed/discarded Easy Apply attempts to failed_jobs.csv so they are skipped during cooldown."""
    file_exists = os.path.isfile(FAILED_JOBS_CSV)
    try:
        with open(FAILED_JOBS_CSV, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["Date", "Job ID", "Title", "Company", "Location", "Reason", "Job URL"])
            writer.writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                job_id,
                title,
                company,
                location,
                reason,
                job_url,
            ])
    except Exception as e:
        logger.debug(f"Failed to record failed job: {e}")


def extract_job_description_text(driver: WebDriver) -> str:
    """Extracts job description text across classic and 2026 SDUI LinkedIn detail panes."""
    desc_text = ""
    try:
        desc_elems = driver.find_elements(
            By.XPATH,
            "//div[@id='job-details'] | "
            "//div[contains(@class, 'jobs-description__content')] | "
            "//div[contains(@class, 'jobs-box__html-content')] | "
            "//article[contains(@class, 'jobs-description__container')] | "
            "//div[contains(@class, 'jobs-search__job-details')]//div[contains(@class, 'hasBreakWordsNoHyphen')] | "
            "//div[contains(@class, 'scaffold-layout__detail')]//div[contains(@class, 'hasBreakWordsNoHyphen')] | "
            "//div[contains(@class, 'scaffold-layout__detail')]//article | "
            "//div[@data-testid='expandable-text-box']"
        )
        for elem in desc_elems:
            txt = (elem.text or "").strip()
            if len(txt) > len(desc_text):
                desc_text = txt
    except Exception:
        pass

    if len(desc_text) < 80:
        try:
            js_txt = driver.execute_script("""
                const detail = document.querySelector(".scaffold-layout__detail, .jobs-search__job-details, [data-sdui-screen*='JobDetails'], main");
                if (!detail) return "";
                const candidates = detail.querySelectorAll("#job-details, article, [data-testid='expandable-text-box'], .jobs-description-content__text");
                let best = "";
                candidates.forEach(c => {
                    const t = (c.innerText || "").trim();
                    if (t.length > best.length) best = t;
                });
                return best;
            """)
            if isinstance(js_txt, str) and len(js_txt) > len(desc_text):
                desc_text = js_txt.strip()
        except Exception:
            pass
    return desc_text


def _extract_location_tokens(locations: list[str] | None) -> list[str]:
    """Extracts lowercase city/region tokens from configured location strings."""
    tokens = []
    for loc in (locations or []):
        parts = [p.strip().lower() for p in str(loc).split(",") if p.strip()]
        if parts:
            tokens.append(parts[0])
            if parts[0] == "gurugram":
                tokens.append("gurgaon")
            elif parts[0] == "bengaluru":
                tokens.append("bangalore")
    return list(dict.fromkeys(tokens))


def is_location_eligible_for_stage(
    stage_name: str,
    job_loc: str,
    stage_locations: list[str] = None,
    other_hub_locations: list[str] = None,
) -> bool:
    """Prevents Stage 1 from wasting quota on off-hub on-site cities returned by LinkedIn."""
    if not job_loc:
        return True
    loc_low = job_loc.lower()
    if "remote" in loc_low:
        return True

    ncr_tokens = ["gurugram", "gurgaon", "noida", "delhi", "faridabad", "ghaziabad", "ncr"]
    indian_off_hub_cities = [
        "chennai", "coimbatore", "jaipur", "indore", "kochi", "chandigarh",
        "kolkata", "ahmedabad", "nagpur", "surat", "bhubaneswar", "thiruvananthapuram"
    ]

    if stage_locations:
        primary_tokens = _extract_location_tokens(stage_locations)
        if any(n in primary_tokens for n in ("gurugram", "noida", "delhi")):
            primary_tokens = list(dict.fromkeys(primary_tokens + ncr_tokens))
        secondary_tokens = _extract_location_tokens(other_hub_locations)
        other_cities = [c for c in secondary_tokens if c not in primary_tokens] + indian_off_hub_cities

        if "stage 1" in stage_name.lower():
            if any(c in loc_low for c in other_cities) and not any(p in loc_low for p in primary_tokens):
                return False
        if "on-site" in loc_low and any(c in loc_low for c in indian_off_hub_cities) and not any(p in loc_low for p in primary_tokens + secondary_tokens):
            return False
        return True

    target_hub_tokens = ncr_tokens + ["bengaluru", "bangalore", "hyderabad", "pune", "mumbai"]
    if "stage 1" in stage_name.lower() or "delhi ncr" in stage_name.lower():
        other_major_hubs = ["bengaluru", "bangalore", "hyderabad", "pune", "mumbai"]
        if any(c in loc_low for c in other_major_hubs + indian_off_hub_cities) and not any(n in loc_low for n in ncr_tokens):
            return False

    if "on-site" in loc_low and any(c in loc_low for c in indian_off_hub_cities) and not any(h in loc_low for h in target_hub_tokens):
        return False

    return True




class LinkedInLimitReached(Exception):
    """Raised when LinkedIn displays application limits or rate limits."""
    pass


def load_applied_job_ids() -> set:
    """Loads previously applied job URLs/IDs from CSV to prevent duplicate applications."""
    if not os.path.isfile(APPLIED_JOBS_CSV):
        return set()
    applied = set()
    try:
        with open(APPLIED_JOBS_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                jid = (row.get("Job ID") or "").strip()
                jurl = (row.get("Job URL") or "").strip()
                if jid:
                    applied.add(jid)
                if jurl:
                    applied.add(jurl)
    except Exception as e:
        logger.warning(f"Could not read applied_jobs.csv: {e}")
    return applied


def record_applied_job(job_id: str, title: str, company: str, location: str, job_url: str, status: str = "Applied (LinkedIn)") -> None:
    """Appends an applied job record to applied_jobs.csv."""
    file_exists = os.path.isfile(APPLIED_JOBS_CSV)
    try:
        with open(APPLIED_JOBS_CSV, "a", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["Date", "Job ID", "Title", "Company", "Location", "Status", "Job URL"])
            writer.writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                job_id,
                title,
                company,
                location,
                status,
                job_url,
            ])
    except Exception as e:
        logger.warning(f"Failed to record applied job: {e}")


def count_applied_today() -> int:
    """Counts how many jobs were successfully applied today in applied_jobs.csv."""
    if not os.path.isfile(APPLIED_JOBS_CSV):
        return 0
    today_str = datetime.now().strftime("%Y-%m-%d")
    count = 0
    try:
        with open(APPLIED_JOBS_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                dt = (row.get("Date") or "").strip()
                st = (row.get("Status") or "").strip()
                if dt.startswith(today_str) and "Applied" in st and "Skipped" not in st:
                    count += 1
    except Exception:
        pass
    return count


def search_and_apply_stage(
    driver: WebDriver,
    config: dict,
    stage_name: str,
    stage_locations: list[str],
    applied_set: set,
    total_applied: int,
    max_apps: int,
    stage_max_pages: int = None,
    stage_freshness_days: int = None,
    run_applied_list: list = None,
    discarded_set: set = None,
    stage_remote_only: bool = False,
    external_jobs_set: set = None,
    run_external_list: list = None,
) -> int:
    """
    Executes search and application for a given location/depth stage.
    """
    if discarded_set is None:
        discarded_set = set()
    if external_jobs_set is None:
        external_jobs_set = set()
    ext_cfg = config.get("external_jobs", {})
    track_external_jobs = ext_cfg.get("enabled", True)

    search_cfg = config.get("search", {})
    personals = config.get("personals", {})
    settings = config.get("settings", {})
    is_dry_run = settings.get("dry_run", False)

    keywords = search_cfg.get("search_terms", ["Software Engineer"])
    bad_words = search_cfg.get("title_bad_words", [])
    mandatory_words = search_cfg.get("title_mandatory_words", [])

    candidate_exp = float(personals.get("total_experience_years", 0) or 0)
    min_exp = float(search_cfg.get("min_experience", 1))
    max_exp = float(search_cfg.get("max_experience", 6))
    max_stretch = float(search_cfg.get("max_experience_stretch", 2.0))

    pause_min = float(settings.get("pause_between_applications_min_sec", 4.0))
    pause_max = float(settings.get("pause_between_applications_max_sec", 8.0))
    freshness_days = stage_freshness_days if stage_freshness_days is not None else search_cfg.get("freshness_days", 7)
    max_pages = stage_max_pages if stage_max_pages is not None else search_cfg.get("max_pages_per_keyword", 3)
    easy_apply_only = search_cfg.get("easy_apply_only", True)
    sort_by_date = search_cfg.get("sort_by_date", True)

    guardrails = config.get("safety_guardrails", {})
    profile_visits_disabled = bool(guardrails.get("profile_scraping_disabled", False))
    auto_connect_hirers = bool(search_cfg.get("auto_connect_job_hirer", False)) and not profile_visits_disabled
    max_hirer_connects = search_cfg.get("max_hirer_connects_per_run", 0)
    total_hirer_connects = 0

    for location in stage_locations:
        if total_applied >= max_apps:
            break

        for keyword in keywords:
            if total_applied >= max_apps:
                break

            seen_query_job_ids = set()
            for page_num in range(1, max_pages + 1):
                if total_applied >= max_apps:
                    break

                search_url = build_linkedin_search_url(
                    keyword=keyword,
                    location=location,
                    page_num=page_num,
                    easy_apply_only=easy_apply_only,
                    sort_by_date=sort_by_date,
                    freshness_days=freshness_days,
                    remote_only=stage_remote_only,
                )

                remote_tag = " [Remote Only]" if stage_remote_only else ""
                logger.info("\n" + "=" * 60)
                logger.info(f">>> [{stage_name}] SEARCHING: \"{keyword}\" in \"{location}\"{remote_tag} (Page {page_num}/{max_pages}, Freshness: {freshness_days}d) <<<")
                logger.info("=" * 60)
                logger.info(f"Loading search URL: {search_url}")

                safe_get(driver, search_url, timeout=35)
                time.sleep(2.5)

                cards_data = extract_card_metadata(driver)
                if not cards_data:
                    logger.info(f"No job cards found on page {page_num}. Moving to next query.")
                    break

                # Detect if LinkedIn wrapped around to identical results from previous page
                current_page_ids = {c["job_id"] for c in cards_data if c.get("job_id")}
                if page_num > 1 and current_page_ids and current_page_ids.issubset(seen_query_job_ids):
                    logger.info(f"Page {page_num} contains identical results to previous page. End of results for this query.")
                    break
                seen_query_job_ids.update(current_page_ids)

                logger.info(f"Found {len(cards_data)} job cards on page {page_num}.")
                is_last_page = (page_num > 1 and len(cards_data) < 5)

                for card_idx, card_info in enumerate(cards_data):
                    if total_applied >= max_apps:
                        break

                    title = card_info["title"]
                    company = card_info["company"]
                    job_loc = card_info["location"] or location
                    job_id = card_info["job_id"]
                    job_url = card_info["job_url"]
                    has_easy_apply = card_info.get("has_easy_apply", True)

                    # 1. Skip if already applied or previously discarded in this session
                    if job_id in applied_set or job_url in applied_set:
                        logger.info(f"  [Skip] Already applied: {title} | {company}")
                        continue
                    if job_id in discarded_set or job_url in discarded_set:
                        logger.info(f"  [Skip] Previously failed/discarded in this session: {title} | {company}")
                        continue
                    if (job_id in external_jobs_set or job_url in external_jobs_set) and not has_easy_apply:
                        logger.info(f"  [Skip] Already tracked in external_jobs.csv: {title} | {company}")
                        continue

                    # 2. Title relevance check & stage location eligibility (instant in-memory filters)
                    if not is_title_relevant(title, bad_words, mandatory_words):
                        logger.info(f"  [Skip] Irrelevant title: \"{title}\" (excluded by title filters)")
                        continue
                    if not is_location_eligible_for_stage(
                        stage_name,
                        job_loc,
                        stage_locations=stage_locations,
                        other_hub_locations=search_cfg.get("fallback_locations", []),
                    ):
                        logger.info(f"  [Skip] Off-hub location for {stage_name}: \"{title}\" ({job_loc})")
                        continue

                    # 3. Card-level Easy Apply check vs External Application tracking
                    if not has_easy_apply:
                        if track_external_jobs:
                            if job_id in external_jobs_set or job_url in external_jobs_set:
                                logger.info(f"  [Skip] Already recorded external job: \"{title}\" | {company}")
                                continue
                            logger.info(f"  📌 External application card: \"{title}\" | {company}")
                            ext_url = None
                            exp_text = "Not specified"
                            try:
                                card_elems = driver.find_elements(
                                    By.XPATH,
                                    f"//div[contains(@componentkey, '{job_id}')] | "
                                    f"//*[@componentkey='job-card-component-ref-{job_id}'] | "
                                    f"//li[@data-occludable-job-id='{job_id}'] | "
                                    f"//div[@data-job-id='{job_id}'] | "
                                    f"//li[contains(@class, 'jobs-search-results__list-item')][.//a[contains(@href, '{job_id}')]] | "
                                    f"//li[contains(@class, 'scaffold-layout__list-item')][.//a[contains(@href, '{job_id}')]]"
                                )
                                target_card = card_elems[0] if card_elems else None
                                if not target_card:
                                    raw_cards = extract_job_cards(driver)
                                    if card_idx < len(raw_cards):
                                        target_card = raw_cards[card_idx]

                                if target_card:
                                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", target_card)
                                    time.sleep(0.2)
                                    clickable_elems = target_card.find_elements(
                                        By.XPATH,
                                        ".//a[contains(@class, 'job-card-list__title') or contains(@class, 'job-card-container__link')] | .//div[contains(@class, 'job-card-container')]"
                                    )
                                    target_click = clickable_elems[0] if clickable_elems else target_card
                                    driver.execute_script("arguments[0].click();", target_click)
                                    time.sleep(1.2)
                                    ext_url = extract_external_apply_url(driver)
                                    desc_text = extract_job_description_text(driver)
                                    if desc_text:
                                        min_r, max_r = parse_experience_range(desc_text)
                                        if min_r is not None and max_r is not None:
                                            exp_text = f"{min_r:g}-{max_r:g} YOE"
                                        elif min_r is not None:
                                            exp_text = f"{min_r:g}+ YOE"
                                    # Extract hiring manager/recruiter into DuckDB CRM
                                    extract_and_record_job_hirer(driver, company=company, job_title=title, job_url=job_url)
                            except Exception as e:
                                logger.debug(f"External card details error: {e}")

                            recorded = record_external_job(
                                job_id=job_id,
                                title=title,
                                company=company,
                                location=job_loc,
                                job_url=job_url,
                                external_url=ext_url,
                                experience=exp_text,
                                config=config,
                            )
                            if recorded:
                                score, tier_lbl = calculate_job_priority(company, title, job_loc, config)
                                logger.info(f"  ★ [EXTERNAL LOGGED] [{tier_lbl} - Score {score}]: \"{title}\" @ \"{company}\"")
                                if run_external_list is not None:
                                    run_external_list.append({
                                        "title": title,
                                        "company": company,
                                        "tier": tier_lbl,
                                        "score": score,
                                        "url": ext_url or job_url,
                                    })
                            external_jobs_set.add(job_id)
                            if job_url:
                                external_jobs_set.add(job_url)
                        else:
                            logger.info(f"  [Skip] No Easy Apply on card: \"{title}\" | {company}")
                        continue

                    # 4. Qualifying card found! Locate and click the card element to open right details pane
                    try:
                        card_elems = driver.find_elements(
                            By.XPATH,
                            f"//div[contains(@componentkey, '{job_id}')] | "
                            f"//*[@componentkey='job-card-component-ref-{job_id}'] | "
                            f"//li[@data-occludable-job-id='{job_id}'] | "
                            f"//div[@data-job-id='{job_id}'] | "
                            f"//li[contains(@class, 'jobs-search-results__list-item')][.//a[contains(@href, '{job_id}')]] | "
                            f"//li[contains(@class, 'scaffold-layout__list-item')][.//a[contains(@href, '{job_id}')]]"
                        )
                        target_card = card_elems[0] if card_elems else None
                        if not target_card:
                            raw_cards = extract_job_cards(driver)
                            if card_idx < len(raw_cards):
                                target_card = raw_cards[card_idx]

                        if target_card:
                            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", target_card)
                            time.sleep(0.3)
                            clickable_elems = target_card.find_elements(
                                By.XPATH,
                                ".//a[contains(@class, 'job-card-list__title') or contains(@class, 'job-card-container__link')] | .//div[contains(@class, 'job-card-container')]"
                            )
                            target_click = clickable_elems[0] if clickable_elems else target_card
                            driver.execute_script("arguments[0].click();", target_click)
                            time.sleep(2.0)
                    except Exception as e:
                        logger.debug(f"Card click error: {e}")

                    # 5. Check experience suitability from job description
                    try:
                        desc_text = extract_job_description_text(driver)
                        if desc_text:
                            suitable, reason = is_experience_suitable(desc_text, candidate_exp, min_exp, max_exp, max_stretch)
                            if not suitable:
                                logger.info(f"  [Skip] Experience mismatch for \"{title}\": {reason}")
                                continue
                    except Exception:
                        pass

                    logger.info(f"\nEvaluating: \"{title}\" at \"{company}\" ({job_loc})")

                    # Extract hiring manager/recruiter into DuckDB CRM
                    hirer_info = extract_and_record_job_hirer(driver, company=company, job_title=title, job_url=job_url)

                    # 6. Look for Easy Apply button
                    easy_btn = find_easy_apply_button(driver)
                    if not easy_btn:
                        if track_external_jobs:
                            if job_id not in external_jobs_set and job_url not in external_jobs_set:
                                logger.info(f"  📌 No Easy Apply button found (external application). Recording...")
                                ext_url = extract_external_apply_url(driver)
                                exp_text = "Not specified"
                                try:
                                    desc_text = extract_job_description_text(driver)
                                    if desc_text:
                                        min_r, max_r = parse_experience_range(desc_text)
                                        if min_r is not None and max_r is not None:
                                            exp_text = f"{min_r:g}-{max_r:g} YOE"
                                        elif min_r is not None:
                                            exp_text = f"{min_r:g}+ YOE"
                                except Exception:
                                    pass
                                recorded = record_external_job(
                                    job_id=job_id,
                                    title=title,
                                    company=company,
                                    location=job_loc,
                                    job_url=job_url,
                                    external_url=ext_url,
                                    experience=exp_text,
                                    config=config,
                                )
                                if recorded:
                                    score, tier_lbl = calculate_job_priority(company, title, job_loc, config)
                                    logger.info(f"  ★ [EXTERNAL LOGGED] [{tier_lbl} - Score {score}]: \"{title}\" @ \"{company}\"")
                                    if run_external_list is not None:
                                        run_external_list.append({
                                            "title": title,
                                            "company": company,
                                            "tier": tier_lbl,
                                            "score": score,
                                            "url": ext_url or job_url,
                                        })
                                external_jobs_set.add(job_id)
                                if job_url:
                                    external_jobs_set.add(job_url)
                            else:
                                logger.info(f"  [Skip] Already recorded external job: {title} | {company}")
                        else:
                            logger.info("  [Skip] No Easy Apply button found (external application).")
                        continue

                    btn_text = (easy_btn.text or "").strip()
                    if "already applied" in btn_text.lower() or "applied" in btn_text.lower():
                        logger.info("  [Skip] Already applied to this job.")
                        applied_set.add(job_id)
                        continue

                    logger.info(f"  -> Clicking '{btn_text}' button...")
                    driver.execute_script("arguments[0].click();", easy_btn)
                    time.sleep(2.0)

                    # Solve Easy Apply modal
                    try:
                        applied_successfully = solve_easy_apply_modal(driver, config)
                    except Exception as e:
                        logger.warning(f"  Unexpected error solving modal for \"{title}\" at {company}: {e}")
                        try:
                            dismiss_modal(driver)
                        except Exception:
                            pass
                        applied_successfully = False

                    if applied_successfully:
                        total_applied += 1
                        applied_set.add(job_id)
                        if run_applied_list is not None:
                            run_applied_list.append({
                                "id": job_id,
                                "title": title,
                                "company": company,
                                "location": job_loc,
                                "url": job_url,
                                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            })
                        if is_dry_run:
                            logger.info(f"  ★ [DRY-RUN VERIFIED] ({total_applied}/{max_apps}): {title} | {company}")
                        else:
                            record_applied_job(job_id, title, company, job_loc, job_url, status="Applied (LinkedIn)")
                            logger.info(f"  ★ SUCCESS ({total_applied}/{max_apps}): Applied to {title} | {company}")

                            # Extract-only by default: avoid visiting recruiter profile URLs during job applications
                            if hirer_info and hirer_info.get("url"):
                                if auto_connect_hirers and total_hirer_connects < max_hirer_connects:
                                    h_url = hirer_info.get("url")
                                    h_name = hirer_info.get("name") or "Hiring Team"
                                    h_headline = hirer_info.get("headline") or ""
                                    try:
                                        from invitation_manager import connect_via_isolated_tab
                                        logger.info(f"  🤝 Attempting auto-connection with job poster: {h_name} ({company})")
                                        c_ok, c_reason = connect_via_isolated_tab(
                                            driver=driver,
                                            profile_url=h_url,
                                            author_name=h_name,
                                            headline=h_headline,
                                            context_url=job_url
                                        )
                                        if c_ok:
                                            total_hirer_connects += 1
                                            logger.info(f"  ✓ Connected with job poster {h_name} ({total_hirer_connects}/{max_hirer_connects} hirers today)")
                                        elif c_reason == "weekly_limit_reached":
                                            logger.warning("  ⚠️ Weekly invitation limit reached during hirer auto-connect.")
                                            auto_connect_hirers = False
                                    except Exception as ce:
                                        logger.debug(f"Could not complete hirer auto-connect: {ce}")
                                else:
                                    logger.info(f"  ✓ Recruiter URL extracted without profile visit: {hirer_info.get('url')}")

                            time.sleep(random.uniform(pause_min, pause_max))
                    else:
                        logger.info(f"  Could not complete Easy Apply application for {title}.")
                        discarded_set.add(job_id)
                        if job_url:
                            discarded_set.add(job_url)
                        if not is_dry_run:
                            record_failed_job(job_id, title, company, job_loc, job_url)

                if is_last_page:
                    logger.info(f"Page {page_num} had {len(cards_data)} cards (< 5). End of results for this query.")
                    break

    return total_applied


def build_location_stages(search_cfg: dict) -> list[dict]:
    """Builds progressive search stages dynamically from config['search']."""
    primary_locations = search_cfg.get("locations") or ["United States"]
    fallback_locations = search_cfg.get("fallback_locations") or []

    freshness_days = search_cfg.get("freshness_days", 7)
    extended_freshness_days = search_cfg.get("extended_freshness_days", 14)
    primary_pages = search_cfg.get("max_pages_per_keyword", 3)
    broad_pages = search_cfg.get("pan_india_pages_per_keyword", 5)
    extended_pages = search_cfg.get("extended_freshness_pages", 3)

    # Separate city-level fallback hubs from country/region-level broad locations
    secondary_cities = [loc for loc in fallback_locations if "," in loc]
    broad_locations = search_cfg.get("broad_locations") or [loc for loc in fallback_locations if "," not in loc]

    global_remote_locations = search_cfg.get("global_remote_locations", ["Worldwide"])
    global_remote_freshness = search_cfg.get("global_remote_freshness_days", 1)
    global_remote_pages = search_cfg.get("global_remote_pages_per_keyword", 4)
    enable_global_remote = search_cfg.get("enable_global_remote_stage", True)

    stages = [
        {
            "name": "Stage 1: Primary Target Locations",
            "locations": primary_locations,
            "max_pages": primary_pages,
            "freshness_days": freshness_days,
            "remote_only": False,
        }
    ]

    if secondary_cities:
        stages.append({
            "name": "Stage 2: Secondary Target Hubs",
            "locations": secondary_cities,
            "max_pages": primary_pages,
            "freshness_days": freshness_days,
            "remote_only": False,
        })

    if broad_locations:
        stages.append({
            "name": "Stage 3: Broad Region Search",
            "locations": broad_locations,
            "max_pages": broad_pages,
            "freshness_days": freshness_days,
            "remote_only": False,
        })

    extended_locs = broad_locations or primary_locations
    stages.append({
        "name": f"Stage {len(stages) + 1}: Extended Freshness Window ({extended_freshness_days} Days)",
        "locations": extended_locs,
        "max_pages": extended_pages,
        "freshness_days": extended_freshness_days,
        "remote_only": False,
    })

    if enable_global_remote and global_remote_locations:
        stages.append({
            "name": f"Stage {len(stages) + 1}: Remote Easy Apply (Past {global_remote_freshness} Day(s))",
            "locations": global_remote_locations,
            "max_pages": global_remote_pages,
            "freshness_days": global_remote_freshness,
            "remote_only": True,
        })
        stages.append({
            "name": f"Stage {len(stages) + 1}: Extended Remote Easy Apply (Past 7 Days)",
            "locations": global_remote_locations,
            "max_pages": global_remote_pages,
            "freshness_days": 7,
            "remote_only": True,
        })

    return stages


def apply_to_linkedin_jobs(driver: WebDriver, config: dict) -> int:
    """
    Main LinkedIn auto applier loop with Progressive Multi-Tier Location & Freshness Fallback
    driven dynamically by config['search'].
    """
    settings = config.get("settings", {})
    is_dry_run = settings.get("dry_run", False)

    logger.info("==================================================")
    if is_dry_run:
        logger.info("   LINKEDIN AUTO APPLIER (DRY-RUN SIMULATION)     ")
    else:
        logger.info("   LINKEDIN AUTO APPLIER                          ")
    logger.info("==================================================")

    search_cfg = config.get("search", {})
    raw_max = search_cfg.get("max_applications_per_run")
    max_apps = raw_max if raw_max is not None else 30
    location_stages = build_location_stages(search_cfg)

    applied_set = load_applied_job_ids()
    discarded_set = load_failed_job_ids(cooldown_days=7)
    external_jobs_set = load_external_job_ids()
    total_applied = 0
    run_applied_list = []
    run_external_list = []

    try:
        for stage_idx, stage in enumerate(location_stages, 1):
            if total_applied >= max_apps:
                logger.info(f"\n🎉 Daily quota of {max_apps} applications fulfilled! Skipping remaining stages.")
                break

            stage_name = stage["name"]
            stage_locations = stage["locations"]
            s_pages = stage["max_pages"]
            s_freshness = stage["freshness_days"]
            s_remote = stage.get("remote_only", False)
            remaining = max_apps - total_applied

            remote_note = " | Remote: TRUE" if s_remote else ""
            logger.info("\n" + "#" * 70)
            logger.info(f"### [{stage_name}] ###")
            logger.info(f"### Hubs: {stage_locations} | Depth: {s_pages} pages | Freshness: {s_freshness}d{remote_note} | Progress: {total_applied}/{max_apps} (Quota Left: {remaining}) ###")
            logger.info("#" * 70)

            total_applied = search_and_apply_stage(
                driver=driver,
                config=config,
                stage_name=stage_name,
                stage_locations=stage_locations,
                applied_set=applied_set,
                total_applied=total_applied,
                max_apps=max_apps,
                stage_max_pages=s_pages,
                stage_freshness_days=s_freshness,
                run_applied_list=run_applied_list,
                discarded_set=discarded_set,
                stage_remote_only=s_remote,
                external_jobs_set=external_jobs_set,
                run_external_list=run_external_list,
            )
    except LinkedInLimitReached as e:
        actual_today = count_applied_today()
        if actual_today > total_applied:
            total_applied = actual_today
        logger.warning("\n" + "=" * 60)
        logger.warning(f"⚠️ Bot paused: LinkedIn daily limit active: {e}")
        logger.warning(f"Successfully recorded {total_applied} applications today before reaching the threshold.")
        logger.warning("=" * 60)

    actual_today = count_applied_today()
    final_count = max(total_applied, actual_today) if not is_dry_run else total_applied

    # Tabular Logging of Applied Jobs
    if run_applied_list:
        logger.info("\n" + "=" * 100)
        logger.info(f"                 APPLIED JOBS TABLE (TOTAL: {len(run_applied_list)})")
        logger.info("=" * 100)
        header = f"{'#':<3} | {'Job Title':<38} | {'Location':<22} | {'Job URL'}"
        logger.info(header)
        logger.info("-" * 100)
        for idx, job in enumerate(run_applied_list, 1):
            short_title = (job['title'][:35] + '...') if len(job['title']) > 38 else job['title']
            short_loc = (job['location'][:19] + '...') if len(job['location']) > 22 else job['location']
            logger.info(f"{idx:<3} | {short_title:<38} | {short_loc:<22} | {job['url']}")
        logger.info("=" * 100 + "\n")

    # Tabular Logging of External Jobs Tracked
    if run_external_list:
        logger.info("\n" + "=" * 100)
        logger.info(f"             EXTERNAL JOBS TRACKED FOR MANUAL APPLICATION (TOTAL: {len(run_external_list)})")
        logger.info("=" * 100)
        ext_header = f"{'#':<3} | {'Priority Tier':<30} | {'Company':<22} | {'Job Title':<32} | {'Direct Link'}"
        logger.info(ext_header)
        logger.info("-" * 100)
        for idx, ext_job in enumerate(run_external_list[:20], 1):
            short_tier = ext_job.get('tier', '')
            comp = ext_job.get('company', '')
            short_comp = (comp[:19] + '...') if len(comp) > 22 else comp
            t = ext_job.get('title', '')
            short_t = (t[:29] + '...') if len(t) > 32 else t
            logger.info(f"{idx:<3} | {short_tier:<30} | {short_comp:<22} | {short_t:<32} | {ext_job.get('url', '')}")
        if len(run_external_list) > 20:
            logger.info(f" ... and {len(run_external_list) - 20} more jobs tracked in external_jobs.csv")
        logger.info("=" * 100)
        logger.info("💾 All external jobs sorted by company priority and saved in: external_jobs.csv\n")


    logger.info("\n" + "=" * 60)
    mode_label = "DRY-RUN SIMULATION COMPLETE" if is_dry_run else "RUN FINISHED"
    logger.info(f"{mode_label}: Verified/Applied to {final_count} eligible jobs on LinkedIn.")
    logger.info("=" * 60)
    return final_count


def main():
    import json
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    driver = None
    try:
        driver = init_browser(config)
        logged_in = verify_linkedin_login(driver)
        if not logged_in:
            logger.error("Authentication failed. Please log in and retry.")
            return

        apply_to_linkedin_jobs(driver, config)
    except Exception as e:
        logger.error(f"Error during job application run: {e}", exc_info=True)
    finally:
        if driver:
            logger.info("Closing browser session...")
            try:
                driver.quit()
            except Exception:
                pass


if __name__ == "__main__":
    main()

