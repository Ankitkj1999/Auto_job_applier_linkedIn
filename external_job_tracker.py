import os
import re
import csv
import logging
from datetime import datetime
from typing import Optional, Tuple, List, Set, Dict

logger = logging.getLogger("LinkedInBot")

EXTERNAL_JOBS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "external_jobs.csv")

# CSV Columns
CSV_HEADERS = [
    "Date Discovered",
    "Priority Tier",
    "Priority Score",
    "Company",
    "Title",
    "Location",
    "Experience Requirement",
    "LinkedIn URL",
    "External Apply URL",
    "Status",
    "Job ID",
]

# --- Default Target Company Priority Tiers ---

DEFAULT_TIER_1_COMPANIES = [
    # Top Tier Tech Giants & Global Platforms
    "google", "amazon", "microsoft", "apple", "meta", "adobe", "salesforce",
    "oracle", "cisco", "atlassian", "intuit", "servicenow", "workday",
    "palantir", "uber", "stripe", "netflix", "spotify", "airbnb", "twitter", "x",
    # Modern Data Stack & Cloud Leaders
    "snowflake", "databricks", "confluent", "mongodb", "elastic", "dbt",
    "fivetran", "teradata", "cloudera", "starburst", "redis", "aws", "gcp",
    "azure", "bigquery",
    # Global Tech Powerhouses
    "walmart", "target", "lowes",
]

DEFAULT_TIER_2_COMPANIES = [
    # Prominent Indian Tech Unicorns & Product Leaders
    "swiggy", "zomato", "zepto", "blinkit", "phonepe", "paytm", "cred",
    "groww", "zerodha", "upstox", "razorpay", "inmobi", "flipkart", "meesho",
    "delhivery", "ola", "airtel", "jio", "urban company", "lenskart", "makemytrip",
    "shadowfax", "spinny", "cars24",
    # Investment Banks, FinTech & GCC Leaders
    "jpmorgan", "jp morgan", "goldman sachs", "morgan stanley", "bny mellon",
    "state street", "blackrock", "fidelity", "barclays", "hsbc", "deutsche bank",
    "standard chartered", "citi", "citigroup", "ubs", "wells fargo", "bank of america",
    "american express", "capital one", "mastercard", "visa", "broadridge",
    "factset", "spglobal", "moody", "bloomberg", "natwest", "macquarie",
    "paypal", "revolut", "robinhood",
    # Global Logistics & Supply Chain
    "maersk", "dhl", "fedex", "ups", "kuehne", "dp world", "db schenker",
    # Healthcare & Life Sciences Tech
    "optum", "unitedhealth", "novartis", "pfizer", "astrazeneca", "sanofi",
    "gsk", "bayer", "eli lilly", "novo nordisk",
]

DEFAULT_PRIORITY_SKILLS = [
    "pyspark", "databricks", "spark", "etl", "elt", "data engineer",
    "data engineering", "big data", "aws", "azure", "gcp", "snowflake", "sql"
]


def normalize_string(val: str) -> str:
    """Normalizes string for robust, case-insensitive comparison."""
    if not val:
        return ""
    # Strip common company suffixes and punctuation
    cleaned = re.sub(r"[^\w\s]", " ", val.lower())
    cleaned = re.sub(r"\b(inc|llc|ltd|limited|corp|corporation|technologies|solutions|technologies india|india|pvt|private)\b", "", cleaned)
    return " ".join(cleaned.split())


def matches_company_list(company: str, company_list: List[str]) -> bool:
    """Checks if company matches any entry in the given list via fuzzy substring/token matching."""
    if not company:
        return False
    norm_comp = normalize_string(company)
    compact_comp = re.sub(r"\s+", "", norm_comp)

    for target in company_list:
        norm_target = normalize_string(target)
        compact_target = re.sub(r"\s+", "", norm_target)
        if not norm_target:
            continue
        if norm_target in norm_comp or norm_comp in norm_target:
            return True
        if compact_target and (compact_target in compact_comp or compact_comp in compact_target):
            return True
    return False


def calculate_job_priority(
    company: str,
    title: str,
    location: str,
    config: Optional[Dict] = None,
) -> Tuple[int, str]:
    """
    Computes priority score (0-130+) and tier string based on:
    1. Company tier (Tier 1 = 100, Tier 2 = 75, Tier 3 = 50)
    2. Skill match in title (PySpark / Databricks = +15, Data Engineer / ETL / Cloud = +10)
    3. Location match (Gurugram / Noida / Delhi NCR / Remote = +15, others = +5)
    """
    ext_cfg = (config or {}).get("external_jobs", {})
    t1_list = ext_cfg.get("tier_1_companies", DEFAULT_TIER_1_COMPANIES)
    t2_list = ext_cfg.get("tier_2_companies", DEFAULT_TIER_2_COMPANIES)
    priority_skills = ext_cfg.get("priority_skills", DEFAULT_PRIORITY_SKILLS)

    # 1. Base company score
    if matches_company_list(company, t1_list):
        base_score = 100
        tier_base = "Tier 1"
    elif matches_company_list(company, t2_list):
        base_score = 75
        tier_base = "Tier 2"
    else:
        base_score = 50
        tier_base = "Tier 3"

    # 2. Location bonus (dynamic from config['search'] if provided, with sensible fallback)
    loc_lower = (location or "").lower()
    search_cfg = (config or {}).get("search", {})
    primary_hub_tokens = [
        loc.split(",")[0].strip().lower()
        for loc in (search_cfg.get("locations") or [])
        if str(loc).strip()
    ]
    secondary_hub_tokens = [
        loc.split(",")[0].strip().lower()
        for loc in (search_cfg.get("fallback_locations") or [])
        if str(loc).strip()
    ]
    if primary_hub_tokens:
        if any(k in loc_lower for k in primary_hub_tokens + ["remote", "hybrid"]):
            loc_bonus = 15
        elif any(k in loc_lower for k in secondary_hub_tokens):
            loc_bonus = 10
        else:
            loc_bonus = 5
    elif any(k in loc_lower for k in ["gurugram", "gurgaon", "noida", "delhi", "remote", "hybrid"]):
        loc_bonus = 15
    elif any(k in loc_lower for k in ["bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "india"]):
        loc_bonus = 10
    else:
        loc_bonus = 5

    # 3. Skill / title alignment bonus
    t_lower = (title or "").lower()
    skill_bonus = 0
    if "pyspark" in t_lower or "databricks" in t_lower:
        skill_bonus = 15
    elif any(s in t_lower for s in priority_skills):
        skill_bonus = 10

    total_score = base_score + loc_bonus + skill_bonus

    # Format Tier display label
    if tier_base == "Tier 1" or total_score >= 110:
        tier_label = "⭐ Tier 1 (High Priority)"
    elif tier_base == "Tier 2" or total_score >= 85:
        tier_label = "⚡ Tier 2 (Target Company)"
    else:
        tier_label = "✓ Tier 3 (Relevant Opportunity)"

    return total_score, tier_label


def load_external_jobs(csv_path: Optional[str] = None) -> List[Dict]:
    """Reads all rows from external_jobs.csv."""
    target_csv = csv_path or EXTERNAL_JOBS_CSV
    if not os.path.isfile(target_csv):
        return []
    rows = []
    try:
        with open(target_csv, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("Job ID") or row.get("LinkedIn URL"):
                    rows.append(row)
    except Exception as e:
        logger.warning(f"Could not read {target_csv}: {e}")
    return rows


def load_external_job_ids(csv_path: Optional[str] = None) -> Set[str]:
    """Loads set of Job IDs and LinkedIn URLs already recorded in external_jobs.csv."""
    recorded = set()
    for row in load_external_jobs(csv_path):
        jid = (row.get("Job ID") or "").strip()
        jurl = (row.get("LinkedIn URL") or "").strip()
        if jid:
            recorded.add(jid)
        if jurl:
            recorded.add(jurl)
            # Add clean URL without tracking params
            clean_url = jurl.split("?")[0].rstrip("/")
            if clean_url:
                recorded.add(clean_url)
    return recorded


def sort_external_jobs_csv(csv_path: Optional[str] = None) -> None:
    """
    Sorts external_jobs.csv in-place:
    1. Priority Score (descending)
    2. Date Discovered (descending / newest first)
    """
    target_csv = csv_path or EXTERNAL_JOBS_CSV
    rows = load_external_jobs(target_csv)
    if not rows:
        return

    def sort_key(row):
        try:
            score = int(row.get("Priority Score", 0))
        except (ValueError, TypeError):
            score = 0
        date_str = row.get("Date Discovered", "")
        return (score, date_str)

    rows.sort(key=sort_key, reverse=True)

    try:
        with open(target_csv, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
            writer.writeheader()
            for r in rows:
                writer.writerow({h: r.get(h, "") for h in CSV_HEADERS})
    except Exception as e:
        logger.warning(f"Failed to sort {target_csv}: {e}")


def record_external_job(
    job_id: str,
    title: str,
    company: str,
    location: str,
    job_url: str,
    external_url: Optional[str] = None,
    experience: Optional[str] = None,
    config: Optional[Dict] = None,
    csv_path: Optional[str] = None,
) -> bool:
    """
    Appends an external job record to external_jobs.csv and auto-sorts it.
    Returns True if recorded, False if already present (deduplicated).
    """
    target_csv = csv_path or EXTERNAL_JOBS_CSV
    existing_ids = load_external_job_ids(target_csv)
    clean_url = (job_url or "").split("?")[0].rstrip("/")

    if job_id and job_id in existing_ids:
        return False
    if job_url and (job_url in existing_ids or clean_url in existing_ids):
        return False

    score, tier_label = calculate_job_priority(
        company=company,
        title=title,
        location=location,
        config=config,
    )

    clean_job_url = clean_url if clean_url else job_url
    direct_apply_url = external_url if external_url else clean_job_url
    exp_req = experience.strip() if experience else "Not specified"
    date_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    new_row = {
        "Date Discovered": date_now,
        "Priority Tier": tier_label,
        "Priority Score": str(score),
        "Company": company or "Unknown",
        "Title": title or "Unknown",
        "Location": location or "Not specified",
        "Experience Requirement": exp_req,
        "LinkedIn URL": clean_job_url,
        "External Apply URL": direct_apply_url,
        "Status": "Pending Manual Apply",
        "Job ID": job_id or "",
    }

    file_exists = os.path.isfile(target_csv)
    try:
        with open(target_csv, "a", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
            if not file_exists:
                writer.writeheader()
            writer.writerow(new_row)

        # Auto-sort the CSV so top priority jobs are immediately on top
        sort_external_jobs_csv(target_csv)
        return True
    except Exception as e:
        logger.warning(f"Failed to record external job: {e}")
        return False


def extract_external_apply_url(driver) -> Optional[str]:
    """
    Extracts the external application URL from the LinkedIn job details pane.
    Checks anchor links, data-apply-url, and button attributes.
    Does NOT navigate away or open popups so the main browser flow remains uninterrupted.
    """
    if not driver:
        return None

    try:
        from selenium.webdriver.common.by import By

        # 1. Check anchor link inside top card apply container
        anchors = driver.find_elements(
            By.XPATH,
            "//div[contains(@class, 'jobs-apply-button--top-card')]//a | "
            "//a[contains(@class, 'jobs-apply-button')] | "
            "//div[contains(@class, 'jobs-s-apply')]//a"
        )
        for a in anchors:
            href = a.get_attribute("href")
            if href and href.startswith("http"):
                return href

        # 2. Check data attributes on apply buttons
        buttons = driver.find_elements(
            By.XPATH,
            "//button[@id='jobs-apply-button-id'] | "
            "//button[contains(@class, 'jobs-apply-button')]"
        )
        for btn in buttons:
            data_url = btn.get_attribute("data-apply-url") or btn.get_attribute("data-job-apply-url")
            if data_url and data_url.startswith("http"):
                return data_url

    except Exception as e:
        logger.debug(f"External URL extraction error: {e}")

    return None


def get_external_job_stats(csv_path: Optional[str] = None) -> Dict:
    """Returns aggregated stats of tracked external jobs."""
    jobs = load_external_jobs(csv_path)
    stats = {
        "total": len(jobs),
        "tier_1": 0,
        "tier_2": 0,
        "tier_3": 0,
        "pending": 0,
        "applied": 0,
    }
    for j in jobs:
        tier = j.get("Priority Tier", "")
        if "Tier 1" in tier:
            stats["tier_1"] += 1
        elif "Tier 2" in tier:
            stats["tier_2"] += 1
        else:
            stats["tier_3"] += 1

        status = j.get("Status", "").lower()
        if "applied" in status:
            stats["applied"] += 1
        else:
            stats["pending"] += 1

    return stats
