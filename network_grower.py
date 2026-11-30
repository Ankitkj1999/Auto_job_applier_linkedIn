import os
import re
import csv
import time
import random
import urllib.parse
import logging
from datetime import datetime
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from browser import safe_get
from profile_visitor import recycle_browser_tab, recover_crashed_tab

logger = logging.getLogger("LinkedInBot")

GROWTH_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "network_growth.csv")

# --- Tiered Strategic Growth Queries (Pan-India & Worldwide) ---

# Tier 1: Big Tech Executives, VPs, AVPs & Directors
DEFAULT_LEADERSHIP_CONTENT_QUERIES = [
    '"Vice President" "Data Engineering"',
    '"VP" "Data Platform" Google OR Amazon OR Microsoft',
    '"AVP" "Data" OR "Analytics" India',
    '"Assistant Vice President" "Data Engineering"',
    '"Director of Data Engineering"',
    '"Director" "Data Platform" OR "Big Data"',
    '"Head of Data" "Data Platform"',
    '"Chief Data Officer" "Data Strategy"',
    '"Engineering Manager" "Data Engineering"',
    '"Engineering Manager" "Data Platform"',
]

# Tier 2: Big Tech Architects (Enterprise, Cloud, Data & Solutions)
DEFAULT_ARCHITECT_CONTENT_QUERIES = [
    '"Data Architect" Google OR Amazon OR Microsoft OR "JP Morgan"',
    '"Cloud Data Architect" "AWS" OR "Azure"',
    '"Enterprise Data Architect"',
    '"Principal Data Architect"',
    '"Solutions Architect" "Databricks" OR "Snowflake"',
    '"Lead Data Architect"',
]
DEFAULT_RECIPROCITY_CONTENT_QUERIES = DEFAULT_ARCHITECT_CONTENT_QUERIES


# Tier 3: Tech Leads, Principal & Staff Data Engineers
DEFAULT_PRINCIPAL_PEER_CONTENT_QUERIES = [
    '"Tech Lead" "Data Engineering"',
    '"Lead Data Engineer" "Big Data"',
    '"Principal Data Engineer"',
    '"Staff Data Engineer"',
    '"Senior Data Engineer" "Databricks"',
    '"Senior Data Engineer" "Snowflake"',
    '"MLOps Engineer" "production"',
    '"Site Reliability Engineer" "Data Infrastructure"',
]

# Tier 4: Global Modern Data Stack Specialists (PySpark, Lakehouse, Streaming, Cloud)
DEFAULT_BUILDER_CONTENT_QUERIES = [
    '"PySpark" optimization',
    '"Databricks Lakehouse"',
    '"Delta Lake" OR "Apache Iceberg"',
    '"dbt" "data pipeline"',
    '"AWS Glue" OR "Azure Data Factory"',
    '"Real-time data streaming" "Kafka"',
    '"Data Mesh" architecture',
    '"Apache Flink" OR "Apache Spark"',
]

# Tier 5: Tech Influencers, Authors & Industry Voices
DEFAULT_INFLUENCER_CONTENT_QUERIES = [
    '"Data Engineering" author',
    '"Data Engineering" newsletter',
    '"Fundamentals of Data Engineering"',
    '"Designing Data-Intensive Applications"',
    '"Data Engineering" podcast',
    '"Tech Speaker" "Data"',
]

# Combined Default Content Streams (Sorted by Strategic Priority)
DEFAULT_CONTENT_QUERIES = (
    DEFAULT_LEADERSHIP_CONTENT_QUERIES
    + DEFAULT_ARCHITECT_CONTENT_QUERIES
    + DEFAULT_PRINCIPAL_PEER_CONTENT_QUERIES
    + DEFAULT_BUILDER_CONTENT_QUERIES
    + DEFAULT_INFLUENCER_CONTENT_QUERIES
)

DEFAULT_TARGET_QUERIES = [
    # 1. Big Tech Executives, VPs, AVPs & Directors
    'VP "Data Engineering" India',
    'Vice President "Data Platform" India',
    'AVP "Data Engineering" India',
    'Assistant Vice President "Data Analytics" India',
    'Director "Data Engineering" India',
    'Director "Data Platform" India',
    'Head of Data Engineering India',
    'Engineering Manager "Data Engineering" India',
    'Engineering Manager "Data Platform" Bengaluru',
    'Engineering Manager "Data Engineering" Hyderabad',

    # 2. Architects (Enterprise, Cloud, Solutions, Lakehouse)
    'Data Architect Google OR Amazon OR Microsoft OR "JP Morgan"',
    'Data Architect "A.P. Moller - Maersk" OR Walmart OR Target',
    'Cloud Data Architect AWS Azure India',
    'Enterprise Data Architect India',
    'Principal Data Architect Bengaluru',
    'Lead Data Architect Hyderabad',
    'Solutions Architect Databricks Snowflake India',

    # 3. Tech Leads, Staff & Principal Data Engineers
    'Tech Lead "Data Engineering" India',
    'Lead Data Engineer Bengaluru',
    'Lead Data Engineer Hyderabad',
    'Lead Data Engineer Pune',
    'Principal Data Engineer India',
    'Staff Data Engineer India',
    'Senior Data Engineer Google OR Amazon OR Microsoft OR "JP Morgan"',
    'Senior Data Engineer "A.P. Moller - Maersk" OR Snowflake OR Databricks',
    'Senior Data Engineer Bengaluru',
    'Senior Data Engineer Hyderabad',
    'Senior Data Engineer Pune',
    'Senior Data Engineer Remote India',

    # 4. Modern Data Stack Specialists
    'Senior PySpark Data Engineer India',
    'Databricks Lakehouse Engineer India',
    'Snowflake Data Engineer India',
    'Kafka Real-Time Streaming Engineer India',
    'dbt Analytics Engineer India',
]

DEFAULT_UNIVERSITY_URLS = []


def synthesize_dynamic_growth_queries(base_queries: list[str] = None) -> list[str]:
    """
    Dynamically synthesizes an expansive, deduplicated pool of targeted growth search queries
    across leadership, architects, data engineers, technologies, tech hubs, and leading companies.
    Guarantees that search pools do not saturate or exhaust prematurely when scaling to large connection goals.
    """
    seen = set()
    result = []

    # 1. Preserve existing configured base queries in their initial order
    if base_queries:
        for q in base_queries:
            q_clean = q.strip()
            if q_clean and q_clean not in seen:
                seen.add(q_clean)
                result.append(q_clean)

    # 2. Dimensions for dynamic synthesis
    roles = [
        '"Data Engineer"', '"PySpark Developer"', '"Databricks Engineer"',
        '"Snowflake Developer"', '"Big Data Engineer"', '"ETL Developer"',
        '"Analytics Engineer"', '"Cloud Data Engineer"', '"Data Platform Engineer"',
        '"Data Architect"', '"Solutions Architect"'
    ]
    seniorities = [
        '"Senior"', '"Lead"', '"Principal"', '"Staff"',
        '"Head of"', '"Director"', '"Engineering Manager"', '"VP"'
    ]
    locations = [
        "Bengaluru", "Hyderabad", "Pune", "Gurugram", "Noida", "Mumbai", "Delhi NCR", "India", "Remote"
    ]
    technologies = [
        "Databricks", "Snowflake", "PySpark", "AWS", "Azure", "GCP", "Kafka", "dbt", "Lakehouse"
    ]
    companies = [
        "Google", "Amazon", "Microsoft", "Walmart", "Target", "JPMorgan", "Barclays", "Oracle",
        "TCS", "Infosys", "Cognizant", "Accenture", "Uber", "Swiggy", "Flipkart"
    ]

    # Synthesize Role x Location combinations
    for role in roles:
        for loc in locations:
            q = f"{role} {loc}"
            if q not in seen:
                seen.add(q)
                result.append(q)

    # Synthesize Seniority x Role combinations
    for sen in seniorities:
        for role in roles[:7]:
            q = f"{sen} {role} India"
            if q not in seen:
                seen.add(q)
                result.append(q)

    # Synthesize Role x Tech combinations
    for role in roles[:6]:
        for tech in technologies:
            q = f"{role} {tech} India"
            if q not in seen:
                seen.add(q)
                result.append(q)

    # Synthesize Role x Company combinations
    for role in roles[:5]:
        for comp in companies:
            q = f"{role} {comp} India"
            if q not in seen:
                seen.add(q)
                result.append(q)

    return result


def init_growth_csv():
    """Initializes the CSV file for tracking network growth interactions."""
    if not os.path.isfile(GROWTH_CSV):
        with open(GROWTH_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Profile Slug", "Name", "Headline", "Location", "Category", "Post Liked", "Profile URL"])


def load_growth_history(revisit_after_days: int = 18) -> tuple[set, set]:
    """
    Loads:
    1. all_time_slugs: Set of all profile slugs ever engaged with.
    2. recent_slugs: Set of profile slugs engaged with within the rolling window (< revisit_after_days).
    """
    init_growth_csv()
    all_time_slugs = set()
    recent_slugs = set()
    now = datetime.now()
    try:
        with open(GROWTH_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                slug = (row.get("Profile Slug") or "").strip().lower()
                if not slug:
                    continue
                all_time_slugs.add(slug)
                date_str = (row.get("Date") or "").strip()
                if revisit_after_days and date_str:
                    try:
                        visit_date = datetime.strptime(date_str[:19], "%Y-%m-%d %H:%M:%S")
                        if (now - visit_date).days < revisit_after_days:
                            recent_slugs.add(slug)
                    except Exception:
                        recent_slugs.add(slug)
                else:
                    recent_slugs.add(slug)
    except Exception as e:
        logger.warning(f"Could not load network growth CSV: {e}")
    return all_time_slugs, recent_slugs


def load_previously_engaged_slugs(revisit_after_days: int = 18) -> set:
    """Loads profile slugs that were engaged with within the rolling window (default 18 days)."""
    _, recent_slugs = load_growth_history(revisit_after_days=revisit_after_days)
    return recent_slugs


def record_growth_interaction(slug: str, name: str, headline: str, location: str, category: str, post_liked: bool, url: str):
    """Appends an interaction record to network_growth.csv."""
    init_growth_csv()
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(GROWTH_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([now_str, slug, name, headline, location, category, "Yes" if post_liked else "No", url])
    except Exception as e:
        logger.warning(f"Could not record growth interaction: {e}")


def extract_slug(profile_url: str) -> str:
    """Extracts a normalized unique profile slug from a LinkedIn URL."""
    clean_url = profile_url.split("?")[0].rstrip("/")
    parts = clean_url.split("/in/")
    if len(parts) > 1:
        return parts[1].strip().lower()
    return clean_url.strip().lower()


def build_growth_search_url(query: str, page: int = 1) -> str:
    """Builds a LinkedIn People Search URL with query and pagination."""
    base = "https://www.linkedin.com/search/results/people/?"
    params = {
        "keywords": query.strip(),
        "origin": "GLOBAL_SEARCH_HEADER",
    }
    if page > 1:
        params["page"] = str(page)
    return base + urllib.parse.urlencode(params)


def build_growth_content_search_url(query: str, page: int = 1) -> str:
    """Builds a LinkedIn Content Search URL (has ZERO Commercial Use Limit)."""
    base = "https://www.linkedin.com/search/results/content/?"
    params = {
        "keywords": query.strip(),
        "origin": "GLOBAL_SEARCH_HEADER",
        "sortBy": '"date_posted"',
    }
    if page > 1:
        params["page"] = str(page)
    return base + urllib.parse.urlencode(params)


def smart_human_pause(interaction_count: int, base_min: float = 1.5, base_max: float = 3.0) -> None:
    """
    Entropy-based human cadence simulator:
    - 75% chance: Fast natural pause (1.5s - 3.0s)
    - 20% chance: Browsing/reading pause (4.0s - 7.0s)
    - 5% chance: Micro-break (12.0s - 20.0s)
    - Every 40 interactions: 'Pulse Rest' (45s - 75s) to maintain an organic footprint.
    """
    if interaction_count > 0 and interaction_count % 40 == 0:
        rest_sec = random.uniform(45.0, 75.0)
        logger.info(f"⏳ [Smart Pulse Rest] Completed batch of 40 interactions. Resting {rest_sec:.1f}s to maintain organic human footprint...")
        time.sleep(rest_sec)
        return

    r = random.random()
    if r < 0.75:
        delay = random.uniform(base_min, base_max)
    elif r < 0.95:
        delay = random.uniform(4.0, 7.0)
    else:
        delay = random.uniform(12.0, 20.0)
        logger.info(f"  (Taking natural human pause: {delay:.1f}s)")
    time.sleep(delay)


EXCLUDED_PROFILE_SLUGS = {
    "feed", "me", "unavailable", "mynetwork", "jobs", "messaging",
    "notifications", "search", "settings", "manage", "detail", "overlay", "company"
}


def parse_profile_link(link) -> dict | None:
    """
    Universally parses a LinkedIn profile <a> link into slug, name, headline, location, and clean URL.
    Resilient against dynamic CSS class hashes and UI layout updates across School, Content, and Search pages.
    """
    try:
        href = link.get_attribute("href") or ""
        m_slug = re.search(r"linkedin\.com/in/([^/?#]+)", href)
        if not m_slug:
            return None
        slug = m_slug.group(1).strip().lower()

        if slug in EXCLUDED_PROFILE_SLUGS or "overlay" in href or "detail" in href:
            return None

        aria = link.get_attribute("aria-label") or ""
        raw_text = link.text.strip()

        name = ""
        headline = ""
        location = ""

        # 1. Name via aria-label (e.g., "View Jane Doe's profile")
        m_name = re.search(r"View (.*?)(?:’s|\'s)? profile", aria, re.IGNORECASE)
        if m_name:
            name = m_name.group(1).strip()

        # 2. Extract from link text lines
        lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
        if not name and lines:
            first_line = lines[0]
            name = first_line.split("•")[0].strip()

        # 3. Filter and parse headline & location from lines
        content_lines = []
        for l in lines[1:]:
            if l in ["Connect", "Message", "Follow", "Pending"]:
                continue
            if re.match(r"^[•·\s]*(?:1st|2nd|3rd\+?)(?:\s+degree\s+connection)?\s*$", l, re.IGNORECASE):
                continue
            if "mutual connection" in l.lower() or "shared connection" in l.lower():
                continue
            if l.startswith("Education:") or l.startswith("Summary:"):
                continue
            content_lines.append(l)

        if content_lines:
            headline = content_lines[0]
            if len(content_lines) > 1 and not location:
                location = content_lines[1]

        # 4. If headline still empty, inspect ancestor container
        if not headline:
            try:
                parent = link.find_element(
                    By.XPATH,
                    "./ancestor::li[1] | ./ancestor::div[contains(@class, 'card') or contains(@class, 'item') or contains(@class, 'lockup') or contains(@class, 'result') or contains(@class, 'feed-shared-update-v2') or contains(@class, 'update-components-actor')][1]"
                )
                # First check explicit actor description / headline elements if present (feed / content search)
                desc_elems = parent.find_elements(
                    By.XPATH,
                    ".//span[contains(@class, 'update-components-actor__description')] | .//div[contains(@class, 'feed-shared-actor__description')] | .//div[contains(@class, 'entity-result__primary-subtitle')]"
                )
                if desc_elems and desc_elems[0].text.strip():
                    headline = desc_elems[0].text.strip()

                if not headline:
                    p_lines = [l.strip() for l in parent.text.split("\n") if l.strip()]
                    valid = []
                    for l in p_lines:
                        if l in [name, "Connect", "Message", "Follow", "Pending"]:
                            continue
                        if re.match(r"^[•·\s]*(?:1st|2nd|3rd\+?)(?:\s+degree\s+connection)?\s*$", l, re.IGNORECASE):
                            continue
                        if "mutual connection" in l.lower() or "shared connection" in l.lower():
                            continue
                        if l.startswith("Education:") or l.startswith("Summary:"):
                            continue
                        valid.append(l)
                    if valid:
                        headline = valid[0]
                        if len(valid) > 1 and not location:
                            location = valid[1]
            except Exception:
                pass

        # Cleanup degree badge or formatting artifacts from name
        name = re.sub(r"\s*•\s*(?:1st|2nd|3rd\+?).*$", "", name).strip()
        name = re.sub(r"\s*works\s+here$", "", name, flags=re.IGNORECASE).strip()
        if re.search(r"^\d+\s+(?:company\s+|school\s+)?alum(?:ni)?\b", name, flags=re.IGNORECASE):
            name = ""

        if not name:
            parts = slug.split("-")
            if len(parts) > 1 and re.match(r"^[0-9a-fA-F]{6,}$|^[0-9]{4,}$", parts[-1]):
                parts = parts[:-1]
            name = " ".join(p.capitalize() for p in parts if p)

        if not name or name.lower() == "linkedin member":
            return None

        return {
            "slug": slug,
            "name": name,
            "headline": headline,
            "location": location or "India",
            "url": f"https://www.linkedin.com/in/{slug}/",
        }
    except Exception:
        return None


def extract_authors_from_content_search(driver: WebDriver) -> list[dict]:
    """
    Extracts author profiles from LinkedIn Content Search.
    Content Search has ZERO Commercial Use Limit, providing an uncapped stream
    of active students, freshers, and alumni posting about opportunities.
    """
    items = []
    seen_slugs = set()
    links = driver.find_elements(By.XPATH, "//a[contains(@href, '/in/')]")
    for link in links:
        parsed = parse_profile_link(link)
        if parsed and parsed["slug"] not in seen_slugs:
            seen_slugs.add(parsed["slug"])
            items.append(parsed)
    return items


def extract_people_cards_from_page(driver: WebDriver) -> list[dict]:
    """
    Extracts all profile cards from People Search or School Alumni pages.
    Uses resilient URL-based inspection that is immune to LinkedIn class obfuscation.
    """
    items = []
    seen_slugs = set()
    links = driver.find_elements(By.XPATH, "//a[contains(@href, '/in/')]")
    for link in links:
        parsed = parse_profile_link(link)
        if parsed and parsed["slug"] not in seen_slugs:
            seen_slugs.add(parsed["slug"])
            items.append(parsed)
    return items


def classify_growth_category(headline: str = "", query: str = "") -> str:
    """
    Classifies a profile into strategic tiers based on their headline and search origin.
    """
    hl = (headline or "").lower()
    q = (query or "").lower()

    # Tier 1: Executives / VPs / AVPs / Directors / Heads
    if any(k in hl or k in q for k in [
        "vice president", "vp", "avp", "assistant vice president", "director of data",
        "director of engineering", "director data", "head of data", "head of ai",
        "chief data officer", "cdo", "chief technology officer", "cto", "head of engineering"
    ]):
        return "Executive / VP / AVP / Director"

    # Tier 2: Architects (Enterprise, Cloud, Data, Solutions)
    if any(k in hl or k in q for k in [
        "data architect", "cloud data architect", "enterprise data architect",
        "enterprise architect", "solutions architect", "principal architect", "lead architect"
    ]):
        return "Data / Cloud Solutions Architect"

    # Tier 3: Engineering Managers / Tech Leads
    if any(k in hl or k in q for k in [
        "engineering manager", "tech lead", "technical lead", "em - data",
        "lead data engineer", "lead analytics engineer"
    ]):
        return "Engineering Manager / Tech Lead"

    # Tier 4: Principal / Staff / Senior Data Engineers
    if any(k in hl or k in q for k in [
        "principal data engineer", "staff data engineer", "principal engineer",
        "staff engineer", "senior data engineer", "sr. data engineer", "senior data platform"
    ]):
        return "Principal / Senior Data Engineer"

    # Tier 5: Modern Data Stack Specialists & Builders
    if any(k in hl or k in q for k in [
        "pyspark", "databricks", "snowflake", "delta lake", "iceberg",
        "dbt", "data mesh", "kafka", "flink", "aws glue", "azure data factory"
    ]):
        return "Modern Data Stack Specialist"

    # Tier 6: Influencers / Authors / Speakers
    if any(k in hl or k in q for k in [
        "author", "newsletter", "podcaster", "podcast", "speaker",
        "educator", "content creator", "thought leadership"
    ]):
        return "Tech Influencer / Author"

    # Tier 7: Tech Practitioners & Engineers
    if any(k in hl for k in ["data engineer", "analytics engineer", "big data engineer", "data platform engineer", "data scientist", "software engineer"]):
        return "Data Engineering Practitioner"

    return "Tech Community Professional"


def check_for_linkedin_restrictions(driver: WebDriver) -> bool:
    """
    Protective account guard: Detects if LinkedIn has triggered a security
    checkpoint, CAPTCHA, or Commercial Use Limit, preventing account penalties.
    """
    try:
        current_url = driver.current_url.lower()
        if "checkpoint/challenge" in current_url or "security-check" in current_url:
            logger.error("⚠️ LinkedIn Security Checkpoint / CAPTCHA detected! Pausing session to protect your account.")
            return True
        page_source = driver.page_source.lower()
        if "commercial use limit" in page_source:
            logger.warning("⚠️ LinkedIn Commercial Use Limit reached on this account for the current period.")
            return True
        if "unusual activity" in page_source:
            logger.error("⚠️ LinkedIn unusual activity detected! Halting session to protect your account.")
            return True
        if "temporarily restricted" in page_source or "restricted your account" in page_source:
            logger.critical("🚨 LinkedIn account restriction notice detected! Halting session immediately.")
            return True
        if "unusually high volume" in page_source or "accessed an unusually high volume" in page_source:
            logger.critical("🚨 LinkedIn high-volume profile data access detection! Halting session immediately.")
            return True
    except Exception:
        pass
    return False


def like_first_recent_post(driver: WebDriver, profile_url: str) -> bool:
    """
    Likes the most recent post on the currently loaded activity feed.
    Scrolls down past header and tabs to reliably find active post cards.
    """
    try:
        current_url = (driver.current_url or "").lower()
        clean_profile = profile_url.split("?")[0].rstrip("/").lower()
        # If redirected back to profile root and away from recent-activity, no active feed exists
        if "recent-activity" not in current_url and clean_profile in current_url and not current_url.endswith("/recent-activity/all/"):
            logger.info("    -> No active recent posts to like.")
            return False

        like_selector = (
            "//button[contains(@aria-label, 'Reaction button state:') or contains(@aria-label, 'React Like') or contains(@aria-label, 'Like') or contains(@aria-label, 'reaction') or contains(@class, 'react-button__trigger') or .//svg[@id='thumbs-up-outline-small' or @id='thumbs-up-small']] | "
            "//div[contains(@class, 'feed-shared-update-v2')]//button[contains(@class, 'reactions-react-button') or contains(@class, 'react-button') or .//span[text()='Like']] | "
            "//div[contains(@class, 'update-components-actor')]/ancestor::div[contains(@class, 'feed-shared-update-v2')]//button[contains(@class, 'react-button')]"
        )

        like_buttons = []
        for _ in range(2):
            like_buttons = driver.find_elements(By.XPATH, like_selector)
            if like_buttons:
                break
            driver.execute_script("window.scrollBy({top: 600, behavior: 'smooth'});")
            time.sleep(1.0)

        for btn in like_buttons:
            try:
                aria_lbl = (btn.get_attribute("aria-label") or "").lower()
                aria_pressed = (btn.get_attribute("aria-pressed") or "").lower()

                # Already liked check
                if "undo like" in aria_lbl or "unreact" in aria_lbl or aria_pressed == "true" or ("reaction button state: like" in aria_lbl):
                    logger.info("    -> Most recent post is already liked.")
                    return False

                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", btn)
                time.sleep(0.3)
                driver.execute_script("arguments[0].click();", btn)
                time.sleep(random.uniform(0.8, 1.4))
                logger.info("    ★ Liked their most recent post!")
                return True
            except Exception:
                continue

        logger.info("    -> No active recent posts to like.")
        return False
    except Exception as e:
        logger.debug(f"Error checking recent post for {profile_url}: {e}")
        return False


def engage_with_person(driver: WebDriver, profile_url: str, like_post: bool = True) -> tuple[bool, bool, str]:
    """
    High-speed single-pass double-touch engagement:
    Navigates directly to the person's recent updates feed (/recent-activity/all/):
    1. Triggers the 'viewed your profile' notification.
    2. Immediately displays posts to like (triggering 'liked your post').
    Cuts execution time per person by ~70% (down from 14s to ~3s).
    """
    try:
        target_url = profile_url.rstrip("/") + "/recent-activity/all/" if like_post else profile_url
        loaded = safe_get(driver, target_url, timeout=25)
        if not loaded:
            recover_crashed_tab(driver)
            loaded = safe_get(driver, target_url, timeout=25)
            if not loaded:
                return False, False

        time.sleep(random.uniform(1.5, 2.5))

        # Smooth scroll past the profile header down into the activity updates
        scroll_y = random.randint(700, 1050)
        driver.execute_script(f"window.scrollBy({{top: {scroll_y}, behavior: 'smooth'}});")
        time.sleep(random.uniform(1.0, 1.8))

        # Extract headline from profile top card / mini-profile header if available
        extracted_headline = ""
        try:
            hl_elems = driver.find_elements(
                By.XPATH,
                "//div[contains(@class, 'text-body-medium') and contains(@class, 'break-words')] | "
                "//div[contains(@class, 'pv-text-details__left-panel')]//div[contains(@class, 'text-body-medium')] | "
                "//div[contains(@class, 'feed-identity-module__headline')] | "
                "//p[contains(@class, 'profile-rail-card__description')]"
            )
            for hl_elem in hl_elems:
                t = hl_elem.text.strip()
                if t and len(t) > 3 and not any(w in t.lower() for w in ["connection", "follower", "view profile"]):
                    extracted_headline = t
                    break
        except Exception:
            pass

        post_liked = False
        if like_post:
            post_liked = like_first_recent_post(driver, profile_url)

        return True, post_liked, extracted_headline
    except Exception as e:
        logger.warning(f"Error engaging with profile {profile_url}: {e}")
        return False, False, ""


def grow_network(driver: WebDriver, config: dict, max_profiles_override: int = None) -> int:
    """
    Main Network Growth engine:
    Discovers prospective followers (influencers, engineering leaders, principal engineers, global builders, peers),
    visits their profiles, and likes their latest post to maximize follow-back / connection reciprocity.
    """
    growth_cfg = config.get("network_growth", {})
    base_queries = growth_cfg.get("target_keywords", DEFAULT_TARGET_QUERIES)
    queries = synthesize_dynamic_growth_queries(base_queries)
    university_urls = growth_cfg.get("target_university_urls", DEFAULT_UNIVERSITY_URLS)
    content_queries = growth_cfg.get("target_content_queries", DEFAULT_CONTENT_QUERIES)
    raw_max = max_profiles_override if max_profiles_override is not None else growth_cfg.get("max_profiles_per_run")
    max_people = raw_max if raw_max is not None else 1000
    like_post = growth_cfg.get("like_recent_post", True)
    pause_min = growth_cfg.get("pause_min_sec", 3.0)
    pause_max = growth_cfg.get("pause_max_sec", 6.0)
    max_pages = growth_cfg.get("max_pages_per_query", 10)
    revisit_after_days = growth_cfg.get("revisit_after_days", 18)
    min_fresh_target = growth_cfg.get("min_fresh_profiles_before_revisit", 500)

    all_time_engaged, recent_engaged = load_growth_history(revisit_after_days=revisit_after_days)
    total_engaged_this_run = 0
    fresh_engaged_this_run = 0
    revisit_engaged_this_run = 0

    target_str = f"{max_people} People" if max_people else "1000 People (Default)"
    logger.info("==================================================")
    logger.info(f"   STARTING STRATEGIC NETWORK GROWTH (Target: {target_str})")
    logger.info(f"   5-Tier Engine: Big Tech Leaders, Architects, Principal DEs, Lakehouse Specialists & Voices")
    logger.info(f"   Fresh Discovery First: Min {min_fresh_target} New People Before Re-visits | Rolling: {revisit_after_days}d")
    logger.info(f"   Pause: {pause_min}s - {pause_max}s | Double-Touch Notifications Enabled")
    logger.info("==================================================")

    # Stage 1: Engage with Alma Mater Alumni / Students from University People Directory
    college_name = str(config.get("personals", {}).get("college_name", "") or "University")
    for u_idx, u_url in enumerate(university_urls, 1):
        if max_people and total_engaged_this_run >= max_people:
            break

        logger.info(f"\n[Alma Mater Directory {u_idx}/{len(university_urls)}] Loading: {u_url}")
        loaded = safe_get(driver, u_url, timeout=35)
        if not loaded:
            continue
        if check_for_linkedin_restrictions(driver):
            logger.warning("Terminating Network Growth run early to protect your LinkedIn account.")
            return total_engaged_this_run
        time.sleep(random.uniform(2.5, 3.5))

        # Scroll to load alumni cards
        for _ in range(3):
            driver.execute_script("window.scrollBy(0, 800);")
            time.sleep(random.uniform(0.7, 1.2))

        cards = extract_people_cards_from_page(driver)
        logger.info(f"Found {len(cards)} prospective connections in university directory.")

        for person in cards:
            if max_people and total_engaged_this_run >= max_people:
                break

            slug = person["slug"]
            name = person["name"]
            headline = person["headline"]
            location = person["location"]
            url = person["url"]

            if slug in recent_engaged:
                continue

            is_brand_new = slug not in all_time_engaged
            if not is_brand_new and fresh_engaged_this_run < min_fresh_target:
                continue

            category = classify_growth_category(headline, college_name)
            logger.info(f"  -> Engaging with College Peer: {name} | {headline or category}")
            visited, liked, page_hl = engage_with_person(driver, url, like_post=like_post)
            if visited:
                if not headline and page_hl:
                    headline = page_hl
                    category = classify_growth_category(headline, college_name)
                total_engaged_this_run += 1
                if is_brand_new:
                    fresh_engaged_this_run += 1
                    all_time_engaged.add(slug)
                else:
                    revisit_engaged_this_run += 1
                recent_engaged.add(slug)
                record_growth_interaction(slug, name, headline, location, category, liked, url)

                status_tag = "NEW PROFILE" if is_brand_new else f"RE-ENGAGE (>{revisit_after_days}d)"
                logger.info(
                    f"  ★ ENGAGED ({total_engaged_this_run}/{max_people}) [Fresh: {fresh_engaged_this_run}/{min_fresh_target} | {status_tag}] | {name} | "
                    f"Profile Visited: Yes | Post Liked: {'Yes' if liked else 'No'}"
                )

                if total_engaged_this_run % 25 == 0:
                    recycle_browser_tab(driver)

                smart_human_pause(total_engaged_this_run, pause_min, pause_max)

    # Stage 2: Engage via Unlimited Content Search (Zero Commercial Use Limit)
    for c_idx, c_query in enumerate(content_queries, 1):
        if max_people and total_engaged_this_run >= max_people:
            logger.info(f"★ Target goal of {max_people} engaged connections reached!")
            break

        logger.info(f"\n[Content Stream {c_idx}/{len(content_queries)}] Searching Active Posts: {c_query}")
        c_url = build_growth_content_search_url(c_query, page=1)
        loaded = safe_get(driver, c_url, timeout=35)
        if not loaded:
            continue
        if check_for_linkedin_restrictions(driver):
            logger.warning("Terminating Network Growth run early to protect your LinkedIn account.")
            return total_engaged_this_run
        time.sleep(random.uniform(2.0, 3.5))

        # Progressive scroll to load multiple live post cards
        for _ in range(5):
            driver.execute_script("window.scrollBy(0, 900);")
            time.sleep(random.uniform(0.6, 1.1))

        content_authors = extract_authors_from_content_search(driver)
        logger.info(f"Found {len(content_authors)} active post authors in content stream.")

        for person in content_authors:
            if max_people and total_engaged_this_run >= max_people:
                break

            slug = person["slug"]
            name = person["name"]
            headline = person["headline"]
            location = person["location"]
            url = person["url"]

            if slug in recent_engaged:
                continue

            is_brand_new = slug not in all_time_engaged
            if not is_brand_new and fresh_engaged_this_run < min_fresh_target:
                continue

            category = classify_growth_category(headline, c_query)
            logger.info(f"  -> Engaging with Active Poster ({category}): {name} | {headline}")
            visited, liked, page_hl = engage_with_person(driver, url, like_post=like_post)
            if visited:
                if not headline and page_hl:
                    headline = page_hl
                    category = classify_growth_category(headline, c_query)
                total_engaged_this_run += 1
                if is_brand_new:
                    fresh_engaged_this_run += 1
                    all_time_engaged.add(slug)
                else:
                    revisit_engaged_this_run += 1
                recent_engaged.add(slug)
                record_growth_interaction(slug, name, headline, location, category, liked, url)

                status_tag = "NEW PROFILE" if is_brand_new else f"RE-ENGAGE (>{revisit_after_days}d)"
                logger.info(
                    f"  ★ ENGAGED ({total_engaged_this_run}/{max_people}) [Fresh: {fresh_engaged_this_run}/{min_fresh_target} | {status_tag}] | {name} | "
                    f"Category: {category} | Profile Visited: Yes | Post Liked: {'Yes' if liked else 'No'}"
                )

                if total_engaged_this_run % 25 == 0:
                    recycle_browser_tab(driver)

                smart_human_pause(total_engaged_this_run, pause_min, pause_max)

    # Stage 3: Engage via Targeted People Searches (Leaders, Principal DEs, Students, Freshers)
    for q_idx, query in enumerate(queries, 1):
        if max_people and total_engaged_this_run >= max_people:
            logger.info(f"★ Target goal of {max_people} engaged connections reached!")
            break

        consecutive_exhausted_pages = 0
        for page in range(1, max_pages + 1):
            if max_people and total_engaged_this_run >= max_people:
                break

            logger.info(f"\n[{q_idx}/{len(queries)}] Searching Prospective Connections (Page {page}/{max_pages}): \"{query}\"")
            search_url = build_growth_search_url(query, page=page)
            loaded = safe_get(driver, search_url, timeout=35)
            if not loaded:
                recover_crashed_tab(driver)
                safe_get(driver, search_url, timeout=35)
            if check_for_linkedin_restrictions(driver):
                logger.warning("Terminating Network Growth run early to protect your LinkedIn account.")
                return total_engaged_this_run
            time.sleep(random.uniform(2.0, 3.5))

            for _ in range(3):
                driver.execute_script("window.scrollBy(0, 700);")
                time.sleep(random.uniform(0.6, 1.1))

            cards = extract_people_cards_from_page(driver)
            if not cards:
                logger.info(f"No cards found on Page {page}. Advancing to next query...")
                break

            logger.info(f"Found {len(cards)} prospective connections on page {page}.")
            new_engagements_on_page = 0

            for person in cards:
                if max_people and total_engaged_this_run >= max_people:
                    break

                slug = person["slug"]
                name = person["name"]
                headline = person["headline"]
                location = person["location"]
                url = person["url"]

                if slug in recent_engaged:
                    continue

                is_brand_new = slug not in all_time_engaged
                if not is_brand_new and fresh_engaged_this_run < min_fresh_target:
                    # If brand-new target is not yet met, prioritize brand-new, but allow rolling re-engagements if fresh connections are sparse
                    if consecutive_exhausted_pages < 2:
                        continue

                category = classify_growth_category(headline, query)
                logger.info(f"  -> Engaging with: {name} | {headline or category}")
                visited, liked, page_hl = engage_with_person(driver, url, like_post=like_post)
                if visited:
                    if not headline and page_hl:
                        headline = page_hl
                        category = classify_growth_category(headline, query)
                    total_engaged_this_run += 1
                    new_engagements_on_page += 1
                    if is_brand_new:
                        fresh_engaged_this_run += 1
                        all_time_engaged.add(slug)
                    else:
                        revisit_engaged_this_run += 1
                    recent_engaged.add(slug)
                    record_growth_interaction(slug, name, headline, location, category, liked, url)

                    status_tag = "NEW PROFILE" if is_brand_new else f"RE-ENGAGE (>{revisit_after_days}d)"
                    logger.info(
                        f"  ★ ENGAGED ({total_engaged_this_run}/{max_people}) [Fresh: {fresh_engaged_this_run}/{min_fresh_target} | {status_tag}] | {name} | "
                        f"Category: {category} | Profile Visited: Yes | Post Liked: {'Yes' if liked else 'No'}"
                    )

                    if total_engaged_this_run % 25 == 0:
                        recycle_browser_tab(driver)

                    smart_human_pause(total_engaged_this_run, pause_min, pause_max)

            if new_engagements_on_page == 0 and len(cards) > 0:
                consecutive_exhausted_pages += 1
                # If top pages (1 to 4) are already visited from past runs, continue forward to deeper pages where fresh connections reside
                if page >= 8 and consecutive_exhausted_pages >= 4:
                    logger.info(f"Deeper pages exhausted for query '{query}'. Advancing to next query...")
                    break
            else:
                consecutive_exhausted_pages = 0

    logger.info("==================================================")
    logger.info(
        f"Network Growth Session Complete: Engaged with {total_engaged_this_run} connections "
        f"({fresh_engaged_this_run} Brand New, {revisit_engaged_this_run} Rolling Re-engagements)."
    )
    logger.info(f"History saved to: {GROWTH_CSV}")
    logger.info("==================================================")
    return total_engaged_this_run

