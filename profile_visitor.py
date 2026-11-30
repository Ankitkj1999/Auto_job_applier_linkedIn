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

logger = logging.getLogger("LinkedInBot")

VISITED_PROFILES_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "visited_profiles.csv")

DEFAULT_TARGET_COMPANIES = [
    # Top Tech Giants & Product Companies
    "google", "amazon", "microsoft", "apple", "meta", "adobe", "salesforce", "oracle",
    "sap", "servicenow", "workday", "cisco", "intuit", "atlassian", "splunk", "palantir-technologies",

    # Cloud & Data Platform Specialists
    "snowflake-computing", "databricks", "confluent", "mongodb-inc", "elastic-co",
    "teradata", "cloudera", "dbt-labs", "fivetran", "starburst-data", "redisinc",

    # Logistics, Supply Chain & Shipping (Including AP Moller Maersk)
    "maersk-group", "dhl", "fedex", "ups",
    "dsv-global-transport-and-logistics", "kuehne-nagel", "dp-world", "dbschenker",
    "delhivery", "shadowfax", "ecom-express-limited",

    # Global Capability Centers (GCCs) & Investment Banks
    "jpmorganchase", "goldman-sachs", "morgan-stanley", "bny-mellon",
    "state-street", "northern-trust-corporation", "blackrock", "fidelity-investments",
    "vanguard", "franklin-templeton", "barclays", "hsbc", "deutsche-bank",
    "standardchartered", "citi", "ubs", "credit-suisse", "nomura", "bnp-paribas",
    "societe-generale", "wellsfargo", "bank-of-america", "american-express",
    "capital-one", "mastercard", "visa", "paypal", "broadridge",
    "factset", "spglobal", "moodys-corporation", "bloomberg-lp",
    "london-stock-exchange-group", "msci-inc", "morningstar", "natwest-group",
    "macquarie-group", "synchrony", "fiserv", "fis",
    "stripe", "adyen", "revolut", "robinhood", "coinbase", "two-sigma", "citadel-llc", "point72", "millennium-management",

    # Retail, E-Commerce & FMCG
    "walmartglobaltechindia", "walmart", "target", "lowes-india", "the-home-depot", "tesco", "tescogroup", "sainsburys", "marks-and-spencer", "ikea",
    "flipkart", "myntra", "meesho", "nykaa-com", "ajio-com", "tatacliq",
    "nike", "adidas", "lululemon", "unilever", "procter-and-gamble", "nestle",
    "mondelez-international", "pepsico", "the-coca-cola-company", "itc-limited",

    # Indian Tech Unicorns & Fintech
    "swiggy-in", "zomato", "zeptonow", "blinkit", "phonepe-internet", "paytm",
    "cred", "groww-in", "zerodha", "upstox", "angelone", "razorpay",
    "cashfree-payments", "pinelabs", "billdesk", "navi-technologies", "jupiter-money",
    "slice-it", "policybazaar-com", "makemytrip.com", "yatra-online-pvt-ltd", "cleartrip",
    "olacabs", "uber-com", "rapido-bike", "ather-energy", "cars24", "spinny",
    "urban-company", "inmobi", "glance-inmobi", "airtel", "jio", "lenskart-com",
    "mamaearth-honasa-consumer-ltd", "purplle-com",

    # Healthcare, Life Sciences & Medical Tech
    "optum", "unitedhealth-group", "novartis", "pfizer", "astrazeneca", "sanofi",
    "gsk", "bayer", "bristol-myers-squibb", "eli-lilly-and-company", "novo-nordisk",
    "johnson-and-johnson", "abbott", "gehealthcare", "philips", "siemens-healthineers",
    "medtronic", "boston-scientific", "stryker",

    # Industrial, Energy, Automotive & Telecom
    "shell", "bp", "chevron", "exxonmobil", "schneider-electric", "siemens",
    "bosch", "bosch-global-software-technologies", "mercedes-benz-rd-india",
    "mercedes-benz-ag", "ford-motor-company", "general-motors", "boeing",
    "boeing-india", "airbus", "honeywell", "john-deere", "caterpillar-inc-",
    "mccormick-&-company", "comcast", "verizon", "ericsson", "nokia",

    # Semiconductors & Hardware Tech
    "intel-corporation", "nvidia", "amd", "qualcomm", "broadcom",
    "texas-instruments", "applied-materials", "nxp-semiconductors", "synopsys",

    # Cybersecurity & Infrastructure
    "palo-alto-networks", "crowdstrike", "zscaler", "fortinet", "nutanix",
    "vmware", "red-hat", "hashicorp",

    # IT Consulting, Services & Analytics
    "deloitte", "pwc-india", "ernstandyoung", "ey-global-delivery-services",
    "kpmg", "accenture", "tata-consultancy-services", "infosys", "wipro",
    "cognizant", "capgemini", "hcltech", "ltimindtree", "persistent-systems",
    "epam-systems", "exl-service", "tiger-analytics", "fractal-analytics",
    "thoughtworks", "cgi", "genpact", "pearson", "nagarro", "publicis-sapient",
    "virtusa", "hexaware-technologies", "mphasis", "coforge", "birlasoft",
    "zensar-technologies", "ust-global", "cyient", "kpit", "sonata-software",
]

DEFAULT_COMPANY_KEYWORDS = [
    "Talent Acquisition",
    "Technical Recruiter",
    "Recruiter",
    "Talent Partner",
    "Human Resources",
    "HR",
    "Talent Acquisition Specialist",
    "Talent Acquisition Partner",
    "Senior Recruiter",
    "Engineering Recruiter",
    "IT Recruiter",
    "Talent Acquisition Lead",
    "Lead Recruiter",
    "Senior Technical Recruiter",
    "Talent Sourcer",
    "Recruitment Lead",
    "People Partner",
]

DEFAULT_CONTENT_QUERIES = [
    '"hiring" "data engineer" "India"',
    '"we are hiring" "data engineer"',
    '"looking for" "pyspark developer"',
    '"hiring" "aws data engineer"',
    '"hiring" "azure data engineer"',
    '"hiring" "gcp data engineer"',
    '"hiring" "snowflake" "data engineer"',
    '"openings" "data engineer"',
    '"talent acquisition" "data engineer"',
    '"hiring" "databricks"',
    '"hiring" "etl developer"',
    '"hiring" "data platform engineer"',
    '"hiring" "analytics engineer"',
    '"looking for" "data engineer" "immediate"',
    '"we are hiring" "pyspark"',
]

DEFAULT_RECRUITER_QUERIES = [
    "Technical Recruiter Data Engineering India",
    "Talent Acquisition Data Engineer Bengaluru",
    "Technical Recruiter Data Engineer Gurugram",
    "Talent Acquisition Data Engineer Hyderabad",
    "Technical Recruiter Data Engineer Pune",
    "Talent Acquisition Data Engineer Mumbai",
    "Technical Recruiter Data Engineer Noida",
    "Hiring Manager Data Engineering India",
    "Engineering Manager Data Platform India",
    "Talent Acquisition Specialist Data Hyderabad",
    "Lead Technical Recruiter Data Pune",
    "Staff Recruiter Data Platform India",
    "Senior Technical Recruiter Cloud Data India",
    "IT Recruiter PySpark AWS India",
    "Lead Technical Recruiter Databricks India",
    "Hiring Manager PySpark Spark India",
    "Talent Acquisition Partner Data Engineering India",
    "Recruiter Big Data AWS Azure India",
]

EXCLUDED_PROFILE_SLUGS = {
    "feed", "me", "unavailable", "mynetwork", "jobs", "messaging",
    "notifications", "search", "settings", "manage", "detail", "overlay", "company"
}


def init_visited_profiles_csv():
    """Initializes the CSV file for tracking visited recruiter/manager profiles."""
    if not os.path.isfile(VISITED_PROFILES_CSV):
        with open(VISITED_PROFILES_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Profile Slug", "Name", "Headline", "Location", "Category", "Post Liked", "Profile URL"])


def load_visitor_history(revisit_after_days: int = 18) -> tuple[set, set]:
    """
    Loads:
    1. all_time_slugs: Set of all profile slugs ever visited.
    2. recent_slugs: Set of profile slugs visited within the rolling window (< revisit_after_days).
    """
    init_visited_profiles_csv()
    all_time_slugs = set()
    recent_slugs = set()
    now = datetime.now()
    try:
        with open(VISITED_PROFILES_CSV, "r", encoding="utf-8") as f:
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
        logger.warning(f"Could not load visited profiles CSV: {e}")
    return all_time_slugs, recent_slugs


def load_previously_visited_slugs(revisit_after_days: int = 18) -> set:
    """Loads profile slugs that were visited within the rolling window (default 18 days)."""
    _, recent_slugs = load_visitor_history(revisit_after_days=revisit_after_days)
    return recent_slugs


def extract_peer_profile_links(driver: WebDriver) -> list[dict]:
    """
    Extracts peer recommendation profile links ('People also viewed' / 'More profiles for you' sidebar).
    Discovers immediate team peers and adjacent engineering managers without burning search queries.
    """
    peers = []
    seen = set()
    try:
        sidebar_links = driver.find_elements(
            By.XPATH,
            "//section[contains(@class, 'aside') or contains(., 'People also viewed') or contains(., 'More profiles') or contains(@class, 'artdeco-card')]//a[contains(@href, '/in/')]"
        )
        for a in sidebar_links:
            try:
                href = a.get_attribute("href") or ""
                m_slug = re.search(r"linkedin\.com/in/([^/?#]+)", href)
                if not m_slug:
                    continue
                slug = m_slug.group(1).strip().lower()
                if slug in EXCLUDED_PROFILE_SLUGS or slug in seen or "translate" in slug:
                    continue
                seen.add(slug)
                clean_url = f"https://www.linkedin.com/in/{slug}/"
                raw_text = a.text.strip()
                name = raw_text.split("\n")[0] if raw_text else "Peer Connection"
                peers.append({
                    "slug": slug,
                    "name": name,
                    "headline": "Team Peer / Recommended Connection",
                    "location": "India",
                    "url": clean_url
                })
            except Exception:
                continue
    except Exception as e:
        logger.debug(f"Peer extraction skipped: {e}")
    return peers


def record_visited_profile(slug: str, name: str, headline: str, location: str, category: str, url: str, post_liked: bool = False):
    """Appends a newly visited profile record to visited_profiles.csv."""
    init_visited_profiles_csv()
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(VISITED_PROFILES_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([now_str, slug, name, headline, location, category, "Yes" if post_liked else "No", url])
    except Exception as e:
        logger.warning(f"Could not write to visited profiles CSV: {e}")


def extract_slug(profile_url: str) -> str:
    """Extracts a normalized unique profile slug from a LinkedIn URL."""
    clean_url = profile_url.split("?")[0].rstrip("/")
    parts = clean_url.split("/in/")
    if len(parts) > 1:
        return parts[1].strip().lower()
    return clean_url.strip().lower()


def build_people_search_url(keywords: str, page: int = 1) -> str:
    """Builds the LinkedIn search URL for People."""
    base = "https://www.linkedin.com/search/results/people/?"
    params = {
        "keywords": keywords,
        "origin": "GLOBAL_SEARCH_HEADER",
    }
    if page > 1:
        params["page"] = str(page)
    return base + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def build_company_people_url(company_slug: str, keyword: str = "Technical Recruiter") -> str:
    """
    Builds a LinkedIn Company People Directory URL.
    Company directories have ZERO Commercial Use Limit on LinkedIn.
    """
    base = f"https://www.linkedin.com/company/{company_slug}/people/?"
    params = {"keywords": keyword}
    return base + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def build_recruiter_content_search_url(query: str, page: int = 1) -> str:
    """
    Builds a LinkedIn Content Search URL for active recruiter hiring posts.
    Has ZERO Commercial Use Limit.
    """
    base = "https://www.linkedin.com/search/results/content/?"
    params = {
        "keywords": query.strip(),
        "origin": "GLOBAL_SEARCH_HEADER",
        "sortBy": '"date_posted"',
    }
    if page > 1:
        params["page"] = str(page)
    return base + urllib.parse.urlencode(params)


def parse_recruiter_link(link) -> dict | None:
    """
    Universally parses a recruiter profile link into slug, name, headline, location, and clean URL.
    Immune to obfuscated CSS classes.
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

        # 1. Name via aria-label
        m_name = re.search(r"View (.*?)(?:’s|\'s)? profile", aria, re.IGNORECASE)
        if m_name:
            name = m_name.group(1).strip()

        # 2. Name from link text
        lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
        if not name and lines:
            first_line = lines[0]
            name = first_line.split("•")[0].strip()

        # 3. Filter headline & location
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
            if len(content_lines) > 1:
                location = content_lines[1]

        # 4. Ancestor container fallback
        if not headline:
            try:
                card = link.find_element(
                    By.XPATH,
                    "./ancestor::li[1] | ./ancestor::div[contains(@class, 'entity-result') or contains(@class, 'reusable-search') or contains(@class, 'search-results') or contains(@class, 'card') or contains(@class, 'item') or contains(@class, 'lockup')][1]"
                )
                subtitle_elems = card.find_elements(By.XPATH, ".//div[contains(@class, 'entity-result__primary-subtitle')] | .//div[contains(@class, 'entity-result__secondary-subtitle')] | .//p")
                if len(subtitle_elems) >= 1:
                    headline = subtitle_elems[0].text.strip()
                if len(subtitle_elems) >= 2:
                    location = subtitle_elems[1].text.strip()
                if not headline:
                    p_lines = [l.strip() for l in card.text.split("\n") if l.strip()]
                    valid = [
                        l for l in p_lines
                        if l not in [name, "Connect", "Message", "Follow", "Pending"]
                        and not re.match(r"^[•·\s]*(?:1st|2nd|3rd\+?)(?:\s+degree\s+connection)?\s*$", l, re.IGNORECASE)
                        and "mutual connection" not in l.lower()
                    ]
                    if valid:
                        headline = valid[0]
                        if len(valid) > 1:
                            location = valid[1]
            except Exception:
                pass

        name = re.sub(r"\s*•\s*(?:1st|2nd|3rd\+?).*$", "", name).strip()
        name = re.sub(r"\s*works\s+here$", "", name, flags=re.IGNORECASE).strip()
        if re.search(r"^\d+\s+(?:company\s+|school\s+)?alum(?:ni)?\b", name, flags=re.IGNORECASE):
            name = ""

        if not name:
            # Fallback to formatting the profile slug into a readable name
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


def extract_profile_links_from_search(driver: WebDriver) -> list:
    """
    Extracts recruiter/hiring manager profile URLs, names, and headlines
    from the current people search page, company directory, or content stream.
    """
    profiles = []
    seen_slugs = set()

    links = driver.find_elements(
        By.XPATH,
        "//a[contains(@href, '/in/') and not(contains(@href, '/in/unavailable/')) and not(contains(@href, '/in/feed/')) and not(contains(@href, '/in/me/'))]"
    )

    for link in links:
        try:
            if not link.is_displayed():
                continue
            parsed = parse_recruiter_link(link)
            if parsed and parsed["slug"] not in seen_slugs:
                seen_slugs.add(parsed["slug"])
                profiles.append(parsed)
        except Exception:
            continue

    return profiles


def deep_scroll_company_directory(driver: WebDriver, max_scrolls: int = 15, stall_limit: int = 2) -> list[dict]:
    """
    Scrolls deeply through a LinkedIn Company People Directory until the absolute bottom is reached
    or no new profiles are loaded ('as deep as it goes').
    Dynamically discovers all recruiters, clicks 'Show more results' buttons if present, and extracts all profile records.
    """
    last_count = 0
    stalled_rounds = 0

    for scroll_idx in range(1, max_scrolls + 1):
        driver.execute_script("window.scrollBy({top: 950, behavior: 'smooth'});")
        time.sleep(random.uniform(0.7, 1.2))

        # Click 'Show more results' / pagination buttons if LinkedIn renders them
        try:
            more_buttons = driver.find_elements(
                By.XPATH,
                "//button[contains(., 'Show more results') or contains(., 'See more results') or contains(., 'Load more') or contains(@class, 'scaffold-finite-scroll__load-button')]"
            )
            for btn in more_buttons:
                if btn.is_displayed():
                    driver.execute_script("arguments[0].click();", btn)
                    time.sleep(random.uniform(0.9, 1.4))
                    break
        except Exception:
            pass

        current_profiles = extract_profile_links_from_search(driver)
        current_count = len(current_profiles)

        if current_count > last_count:
            stalled_rounds = 0
            last_count = current_count
        else:
            stalled_rounds += 1
            if stalled_rounds >= stall_limit and current_count > 0:
                # Reached the bottom of the company directory
                break

    return extract_profile_links_from_search(driver)


def recycle_browser_tab(driver: WebDriver) -> bool:
    """
    Recycles the current browser tab by opening a fresh tab and closing old ones.
    Purges Chromium memory and DOM allocations to prevent renderer crashes.
    """
    try:
        old_handles = list(driver.window_handles)
        driver.switch_to.new_window('tab')
        new_tab = driver.current_window_handle

        for h in old_handles:
            try:
                driver.switch_to.window(h)
                driver.close()
            except Exception:
                pass

        driver.switch_to.window(new_tab)
        logger.info("  [Tab Recycled] Fresh browser tab created to purge memory footprint.")
        return True
    except Exception as e:
        logger.warning(f"Could not recycle browser tab: {e}")
        return False


def recover_crashed_tab(driver: WebDriver) -> bool:
    """
    Recovers from a crashed tab or dead window by creating a new active tab.
    """
    try:
        handles = list(driver.window_handles)
        if handles:
            try:
                driver.switch_to.window(handles[0])
                driver.get("about:blank")
                return True
            except Exception:
                pass
        driver.switch_to.new_window('tab')
        time.sleep(1.0)
        logger.info("  [Recovery] Successfully spawned new tab after tab crash.")
        return True
    except Exception as e:
        logger.warning(f"Failed to recover crashed tab: {e}")
        return False


def check_for_linkedin_restrictions(driver: WebDriver) -> bool:
    """
    Detects if LinkedIn has triggered a security checkpoint, CAPTCHA, or Commercial Use Limit.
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


def smart_human_pause(interaction_count: int, base_min: float = 1.5, base_max: float = 3.5) -> None:
    """
    Entropy-based human cadence simulator:
    - 75% fast human pauses (1.5s - 3.5s)
    - 20% reading pauses (4.0s - 7.0s)
    - 5% micro-breaks (10.0s - 16.0s)
    - Every 40 interactions: 'Pulse Rest' (45s - 75s) to maintain an organic footprint.
    """
    if interaction_count > 0 and interaction_count % 40 == 0:
        rest_sec = random.uniform(45.0, 75.0)
        logger.info(f"⏳ [Smart Pulse Rest] Completed batch of 40 visits. Resting {rest_sec:.1f}s to maintain organic human footprint...")
        time.sleep(rest_sec)
        return

    r = random.random()
    if r < 0.75:
        delay = random.uniform(base_min, base_max)
    elif r < 0.95:
        delay = random.uniform(4.0, 7.0)
    else:
        delay = random.uniform(10.0, 16.0)
        logger.info(f"  (Taking natural human pause: {delay:.1f}s)")
    time.sleep(delay)


def like_first_recent_post(driver: WebDriver, profile_url: str) -> bool:
    """
    Likes the most recent post on the currently loaded activity feed if present.
    Scrolls down past header and tabs to reliably find active post cards, with reaction diversity.
    """
    try:
        current_url = (driver.current_url or "").lower()
        clean_profile = profile_url.split("?")[0].rstrip("/").lower()
        # If redirected back to profile root and away from recent-activity, no active feed exists
        if "recent-activity" not in current_url and clean_profile in current_url and not current_url.endswith("/recent-activity/all/"):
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

                if "undo like" in aria_lbl or "unreact" in aria_lbl or aria_pressed == "true" or ("reaction button state: like" in aria_lbl):
                    return False

                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", btn)
                time.sleep(0.3)

                # Attempt diverse reaction
                r = random.random()
                reaction = "PRAISE" if r < 0.15 else ("INTEREST" if r < 0.25 else ("EMPATHY" if r < 0.30 else "LIKE"))
                if reaction != "LIKE":
                    try:
                        from selenium.webdriver.common.action_chains import ActionChains
                        ActionChains(driver).move_to_element(btn).pause(0.3).perform()
                        time.sleep(0.3)
                        rx_btns = driver.find_elements(
                            By.XPATH,
                            f"//button[@data-reaction-type='{reaction}' or contains(@aria-label, '{reaction.capitalize()}') or contains(@data-test-reactions-icon-type, '{reaction.lower()}')]"
                        )
                        if rx_btns and rx_btns[0].is_displayed():
                            driver.execute_script("arguments[0].click();", rx_btns[0])
                            time.sleep(random.uniform(0.8, 1.4))
                            logger.info(f"    ★ Reacted ({reaction}) to their recent hiring post!")
                            return True
                    except Exception:
                        pass

                driver.execute_script("arguments[0].click();", btn)
                time.sleep(random.uniform(0.8, 1.4))
                logger.info("    ★ Liked their most recent post / hiring update!")
                return True
            except Exception:
                continue
        return False
    except Exception as e:
        logger.debug(f"Error checking recent post for {profile_url}: {e}")
        return False


def engage_with_recruiter(driver: WebDriver, profile_url: str, like_post: bool = True, enable_peer_discovery: bool = True) -> tuple[bool, bool, list[dict]]:
    """
    High-speed single-pass double-touch recruiter engagement:
    Navigates directly to the recruiter's recent activity feed (/recent-activity/all/):
    1. Triggers a 'viewed your profile' notification.
    2. Immediately renders recent posts/hiring announcements to like.
    3. Extracts sidebar peer recommendations for organic discovery flywheel.
    """
    try:
        target_url = profile_url.rstrip("/") + "/recent-activity/all/" if like_post else profile_url
        loaded = safe_get(driver, target_url, timeout=30)
        if not loaded:
            recover_crashed_tab(driver)
            loaded = safe_get(driver, target_url, timeout=30)
            if not loaded:
                return False, False, []

        time.sleep(random.uniform(1.5, 2.5))

        # Smooth scroll past profile header down into activity feed
        scroll_y = random.randint(700, 1050)
        driver.execute_script(f"window.scrollBy({{top: {scroll_y}, behavior: 'smooth'}});")
        time.sleep(random.uniform(1.0, 1.8))

        post_liked = False
        if like_post:
            post_liked = like_first_recent_post(driver, profile_url)

        peers = extract_peer_profile_links(driver) if enable_peer_discovery else []

        return True, post_liked, peers
    except Exception as e:
        logger.warning(f"Error visiting recruiter profile {profile_url}: {e}")
        return False, False, []


def visit_profile(driver: WebDriver, profile_url: str) -> bool:
    """
    Visits a recruiter or hiring manager's profile (backward compatibility helper).
    """
    visited, _, _ = engage_with_recruiter(driver, profile_url, like_post=False, enable_peer_discovery=False)
    return visited


def visit_recruiter_profiles(driver: WebDriver, config: dict, max_visits_override: int = None) -> int:
    """
    Scalable Multi-Stream Recruiter Profile Visitor:
    1. Top Tier Employer Company Directories (/company/{slug}/people/) -> Zero CUL
    2. Active Hiring Content Streams (/search/results/content/) -> Zero CUL
    3. Targeted People Search Queries -> Fallback
    """
    visitor_cfg = config.get("profile_visitor", {})
    companies = visitor_cfg.get("target_companies", DEFAULT_TARGET_COMPANIES)
    company_keywords = visitor_cfg.get("company_recruiter_keywords", DEFAULT_COMPANY_KEYWORDS)
    content_queries = visitor_cfg.get("content_hiring_queries", DEFAULT_CONTENT_QUERIES)
    search_queries = visitor_cfg.get("search_queries", DEFAULT_RECRUITER_QUERIES)

    raw_max = max_visits_override if max_visits_override is not None else visitor_cfg.get("max_visits_per_run")
    max_visits = raw_max if raw_max is not None else 500
    like_post = visitor_cfg.get("like_recent_post", True)
    pause_min = visitor_cfg.get("pause_min_sec", 1.5)
    pause_max = visitor_cfg.get("pause_max_sec", 3.5)
    max_pages_per_query = visitor_cfg.get("max_pages_per_query", 5)
    revisit_after_days = visitor_cfg.get("revisit_after_days", 18)
    enable_peer_discovery = visitor_cfg.get("enable_peer_discovery", True)
    min_fresh_target = visitor_cfg.get("min_fresh_profiles_before_revisit", 250)

    all_time_visited, recent_visited = load_visitor_history(revisit_after_days=revisit_after_days)
    peer_queue = []
    total_visited_this_run = 0
    fresh_visited_this_run = 0
    revisit_visited_this_run = 0

    target_str = f"{max_visits} Visits" if max_visits else "500 Visits (Default)"
    logger.info("==================================================")
    logger.info(f"   STARTING SCALABLE RECRUITER VISITOR (Target: {target_str})")
    logger.info(f"   Fresh Discovery First: Min {min_fresh_target} New People Before Re-visits | Rolling: {revisit_after_days}d")
    logger.info(f"   Double-Touch (View + Like): {like_post} | Peer Flywheel: {enable_peer_discovery}")
    logger.info(f"   Pause: {pause_min}s - {pause_max}s | Pulse Rest: every 40 visits")
    logger.info("==================================================")

    # -------------------------------------------------------------
    # Stage 1: Top Tier Tech & GCC Company Directories (Zero CUL)
    # -------------------------------------------------------------
    for c_idx, company_slug in enumerate(companies, 1):
        if max_visits and total_visited_this_run >= max_visits:
            break

        keyword = company_keywords[(c_idx - 1) % len(company_keywords)]
        comp_url = build_company_people_url(company_slug, keyword=keyword)
        logger.info(f"\n[Company Directory {c_idx}/{len(companies)}] Loading: {company_slug.title()} ({keyword})")
        loaded = safe_get(driver, comp_url, timeout=35)
        if not loaded:
            continue
        if check_for_linkedin_restrictions(driver):
            logger.warning("Terminating run early to protect your LinkedIn account.")
            return total_visited_this_run
        time.sleep(random.uniform(2.5, 3.5))

        recruiters = deep_scroll_company_directory(driver, max_scrolls=15)

        # Smart Fallback: If 0 recruiters were found for the specific keyword, retry with broad high-yield keywords
        if len(recruiters) == 0:
            fallback_keywords = ["Talent Acquisition", "Recruiter", "HR"]
            for fb_kw in fallback_keywords:
                if fb_kw.lower() == keyword.lower():
                    continue
                logger.info(f"  No recruiters found for '{keyword}'. Retrying broad fallback '{fb_kw}' at {company_slug.title()}...")
                fb_url = build_company_people_url(company_slug, keyword=fb_kw)
                fb_loaded = safe_get(driver, fb_url, timeout=30)
                if not fb_loaded:
                    continue
                time.sleep(random.uniform(2.0, 3.0))
                recruiters = deep_scroll_company_directory(driver, max_scrolls=15)
                if len(recruiters) > 0:
                    logger.info(f"  ★ Fallback '{fb_kw}' succeeded: Deep scroll loaded {len(recruiters)} recruiters at {company_slug.title()}!")
                    break

        logger.info(f"Found {len(recruiters)} total recruiters loaded at {company_slug.title()}.")

        for rec in recruiters:
            if max_visits and total_visited_this_run >= max_visits:
                break

            slug = rec["slug"]
            name = rec["name"]
            headline = rec["headline"]
            location = rec["location"]
            url = rec["url"]

            if slug in recent_visited:
                continue

            is_brand_new = slug not in all_time_visited
            if not is_brand_new and fresh_visited_this_run < min_fresh_target:
                continue

            logger.info(f"  -> Visiting Recruiter: {name} | {headline or company_slug.title()}")
            visited, liked, peers = engage_with_recruiter(driver, url, like_post=like_post, enable_peer_discovery=enable_peer_discovery)
            if visited:
                total_visited_this_run += 1
                if is_brand_new:
                    fresh_visited_this_run += 1
                    all_time_visited.add(slug)
                else:
                    revisit_visited_this_run += 1
                recent_visited.add(slug)
                category = f"{company_slug.title()} Recruiter"
                record_visited_profile(slug, name, headline, location, category, url, post_liked=liked)

                for p in peers:
                    if p["slug"] not in recent_visited and not any(q["slug"] == p["slug"] for q in peer_queue):
                        peer_queue.append(p)

                like_str = " | Post Liked: Yes" if liked else ""
                status_tag = "NEW" if is_brand_new else f"REVISIT (>{revisit_after_days}d)"
                count_str = f"{total_visited_this_run}/{max_visits}" if max_visits else f"{total_visited_this_run}"
                logger.info(f"  ★ VISITED ({count_str}) [Fresh: {fresh_visited_this_run}/{min_fresh_target} | {status_tag}] | {name}{like_str}")

                if total_visited_this_run % 25 == 0:
                    recycle_browser_tab(driver)

                smart_human_pause(total_visited_this_run, pause_min, pause_max)

    # -------------------------------------------------------------
    # Stage 2: Active Hiring Content Streams (Zero CUL)
    # -------------------------------------------------------------
    for q_idx, c_query in enumerate(content_queries, 1):
        if max_visits and total_visited_this_run >= max_visits:
            logger.info(f"★ Target goal of {max_visits} visited profiles reached!")
            break

        logger.info(f"\n[Active Hiring Stream {q_idx}/{len(content_queries)}] Searching Posts: {c_query}")
        c_url = build_recruiter_content_search_url(c_query, page=1)
        loaded = safe_get(driver, c_url, timeout=35)
        if not loaded:
            continue
        if check_for_linkedin_restrictions(driver):
            logger.warning("Terminating run early to protect your LinkedIn account.")
            return total_visited_this_run
        time.sleep(random.uniform(2.0, 3.5))

        for _ in range(4):
            driver.execute_script("window.scrollBy(0, 900);")
            time.sleep(random.uniform(0.6, 1.1))

        content_recruiters = extract_profile_links_from_search(driver)
        logger.info(f"Found {len(content_recruiters)} hiring recruiters in content stream.")

        for rec in content_recruiters:
            if max_visits and total_visited_this_run >= max_visits:
                break

            slug = rec["slug"]
            name = rec["name"]
            headline = rec["headline"]
            location = rec["location"]
            url = rec["url"]

            if slug in recent_visited:
                continue

            is_brand_new = slug not in all_time_visited
            if not is_brand_new and fresh_visited_this_run < min_fresh_target:
                continue

            logger.info(f"  -> Visiting Active Hiring Recruiter: {name} | {headline or 'Hiring Poster'}")
            visited, liked, peers = engage_with_recruiter(driver, url, like_post=like_post, enable_peer_discovery=enable_peer_discovery)
            if visited:
                total_visited_this_run += 1
                if is_brand_new:
                    fresh_visited_this_run += 1
                    all_time_visited.add(slug)
                else:
                    revisit_visited_this_run += 1
                recent_visited.add(slug)
                category = "Active Hiring Recruiter"
                record_visited_profile(slug, name, headline, location, category, url, post_liked=liked)

                for p in peers:
                    if p["slug"] not in recent_visited and not any(q["slug"] == p["slug"] for q in peer_queue):
                        peer_queue.append(p)

                like_str = " | Post Liked: Yes" if liked else ""
                status_tag = "NEW" if is_brand_new else f"REVISIT (>{revisit_after_days}d)"
                count_str = f"{total_visited_this_run}/{max_visits}" if max_visits else f"{total_visited_this_run}"
                logger.info(f"  ★ VISITED ({count_str}) [Fresh: {fresh_visited_this_run}/{min_fresh_target} | {status_tag}] | {name}{like_str}")

                if total_visited_this_run % 25 == 0:
                    recycle_browser_tab(driver)

                smart_human_pause(total_visited_this_run, pause_min, pause_max)

    # -------------------------------------------------------------
    # Stage 3: Targeted People Search Queries (Fallback)
    # -------------------------------------------------------------
    for s_idx, query in enumerate(search_queries, 1):
        if max_visits and total_visited_this_run >= max_visits:
            logger.info(f"★ Target goal of {max_visits} visited profiles reached!")
            break

        consecutive_exhausted_pages = 0
        for page in range(1, max_pages_per_query + 1):
            if max_visits and total_visited_this_run >= max_visits:
                break

            logger.info(f"\n[People Search {s_idx}/{len(search_queries)}] Searching (Page {page}/{max_pages_per_query}): \"{query}\"")
            search_url = build_people_search_url(query, page=page)
            loaded = safe_get(driver, search_url, timeout=35)
            if not loaded:
                recover_crashed_tab(driver)
                safe_get(driver, search_url, timeout=35)
            if check_for_linkedin_restrictions(driver):
                logger.warning("Terminating run early to protect your LinkedIn account.")
                return total_visited_this_run
            time.sleep(random.uniform(2.5, 3.5))

            for _ in range(3):
                driver.execute_script("window.scrollBy(0, 700);")
                time.sleep(random.uniform(0.6, 1.1))

            profile_items = extract_profile_links_from_search(driver)
            if not profile_items:
                logger.info(f"No more profiles found on Page {page}. Advancing to next query...")
                break

            logger.info(f"Found {len(profile_items)} profiles on page {page}.")
            new_visits_on_page = 0

            for prof in profile_items:
                if max_visits and total_visited_this_run >= max_visits:
                    break

                slug = prof["slug"]
                name = prof["name"]
                headline = prof["headline"]
                location = prof["location"]
                url = prof["url"]

                if slug in recent_visited:
                    continue

                is_brand_new = slug not in all_time_visited
                if not is_brand_new and fresh_visited_this_run < min_fresh_target:
                    continue

                logger.info(f"  -> Visiting profile: {name} | {headline or 'Recruiter/Manager'}")
                visited, liked, peers = engage_with_recruiter(driver, url, like_post=like_post, enable_peer_discovery=enable_peer_discovery)
                if visited:
                    total_visited_this_run += 1
                    new_visits_on_page += 1
                    if is_brand_new:
                        fresh_visited_this_run += 1
                        all_time_visited.add(slug)
                    else:
                        revisit_visited_this_run += 1
                    recent_visited.add(slug)
                    record_visited_profile(slug, name, headline, location, query, url, post_liked=liked)

                    for p in peers:
                        if p["slug"] not in recent_visited and not any(q["slug"] == p["slug"] for q in peer_queue):
                            peer_queue.append(p)

                    like_str = " | Post Liked: Yes" if liked else ""
                    status_tag = "NEW" if is_brand_new else f"REVISIT (>{revisit_after_days}d)"
                    count_str = f"{total_visited_this_run}/{max_visits}" if max_visits else f"{total_visited_this_run}"
                    logger.info(f"  ★ VISITED ({count_str}) [Fresh: {fresh_visited_this_run}/{min_fresh_target} | {status_tag}] | {name}{like_str}")

                    if total_visited_this_run % 25 == 0:
                        recycle_browser_tab(driver)

                    smart_human_pause(total_visited_this_run, pause_min, pause_max)

            if new_visits_on_page == 0 and len(profile_items) > 0:
                consecutive_exhausted_pages += 1
                if consecutive_exhausted_pages >= 2:
                    break
            else:
                consecutive_exhausted_pages = 0

    # -------------------------------------------------------------
    # Stage 4: Peer Recommendation Flywheel ("People Also Viewed")
    # -------------------------------------------------------------
    if enable_peer_discovery and peer_queue and (not max_visits or total_visited_this_run < max_visits):
        unvisited_peers = [p for p in peer_queue if p["slug"] not in recent_visited]
        if unvisited_peers:
            logger.info(f"\n==================================================")
            logger.info(f"   >>> [Stage 4: Peer Recommendation Flywheel] Processing {len(unvisited_peers)} Discovered Peers <<<")
            logger.info(f"==================================================")

            for p_idx, peer in enumerate(unvisited_peers, 1):
                if max_visits and total_visited_this_run >= max_visits:
                    break

                slug = peer["slug"]
                name = peer["name"]
                headline = peer["headline"]
                location = peer["location"]
                url = peer["url"]

                if slug in recent_visited:
                    continue

                is_brand_new = slug not in all_time_visited
                if not is_brand_new and fresh_visited_this_run < min_fresh_target:
                    continue

                logger.info(f"  -> Visiting Peer Referral: {name} | {headline}")
                visited, liked, more_peers = engage_with_recruiter(driver, url, like_post=like_post, enable_peer_discovery=False)
                if visited:
                    total_visited_this_run += 1
                    if is_brand_new:
                        fresh_visited_this_run += 1
                        all_time_visited.add(slug)
                    else:
                        revisit_visited_this_run += 1
                    recent_visited.add(slug)
                    record_visited_profile(slug, name, headline, location, "Peer Referral", url, post_liked=liked)

                    like_str = " | Post Liked: Yes" if liked else ""
                    status_tag = "NEW" if is_brand_new else f"REVISIT (>{revisit_after_days}d)"
                    count_str = f"{total_visited_this_run}/{max_visits}" if max_visits else f"{total_visited_this_run}"
                    logger.info(f"  ★ VISITED ({count_str}) [Fresh: {fresh_visited_this_run}/{min_fresh_target} | {status_tag}] | {name}{like_str}")

                    if total_visited_this_run % 25 == 0:
                        recycle_browser_tab(driver)

                    smart_human_pause(total_visited_this_run, pause_min, pause_max)

    logger.info("==================================================")
    logger.info(
        f"Profile Visiting Complete: Visited {total_visited_this_run} profiles "
        f"({fresh_visited_this_run} Brand New, {revisit_visited_this_run} Rolling Re-visits)."
    )
    logger.info(f"Saved history to: {VISITED_PROFILES_CSV}")
    logger.info("==================================================")
    return total_visited_this_run
