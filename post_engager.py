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

LIKED_POSTS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "liked_posts.csv")
HOT_LEADS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hot_leads.csv")

EMAIL_REGEX = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b')
LINK_REGEX = re.compile(
    r'\bhttps?://(?:forms\.gle|docs\.google\.com/forms|bit\.ly|tinyurl\.com|typeform\.com|linktr\.ee|t\.co|notion\.site|airtable\.com)[^\s<>"\']+\b',
    re.IGNORECASE
)


def init_hot_leads_csv():
    """Initializes hot_leads.csv to store direct hiring manager emails and application forms."""
    if not os.path.isfile(HOT_LEADS_CSV):
        with open(HOT_LEADS_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Author", "Search Query", "Extracted Emails", "Application Links", "Snippet Preview", "Post URL"])


def extract_and_record_hot_lead(author: str, query: str, snippet: str, url: str):
    """Detects direct hiring contact details (emails, Google forms, application links) and saves to hot_leads.csv."""
    if not snippet:
        return
    emails = EMAIL_REGEX.findall(snippet)
    links = LINK_REGEX.findall(snippet)

    clean_emails = [
        e for e in emails
        if not any(bad in e.lower() for bad in ["example.com", "test.com", "sentry.io", "domain.com", ".png", ".jpg", ".jpeg", ".svg"])
    ]
    if not clean_emails and not links:
        return

    init_hot_leads_csv()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    email_str = "; ".join(dict.fromkeys(clean_emails)) if clean_emails else ""
    link_str = "; ".join(dict.fromkeys(links)) if links else ""

    try:
        with open(HOT_LEADS_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([now_str, author, query, email_str, link_str, snippet[:200], url])
        logger.info(f"  🔥 HOT LEAD CAPTURED | Author: {author} | Email: {email_str or 'N/A'} | Link: {link_str or 'N/A'}")
    except Exception as e:
        logger.warning(f"Could not write to hot_leads.csv: {e}")

DEFAULT_QUERIES = [
    # 1. Direct First-Person Hiring Manager / Decision Maker Signals
    '"my team is hiring" "data engineer"',
    '"join my team" "data engineer"',
    '"join our team" "data engineer"',
    '"growing our team" "data engineer"',
    '"expanding our team" "data engineer"',
    '"building our team" "data engineer"',
    '"my team is looking for" "data engineer"',
    '"I am hiring" "data engineer"',
    '"I\'m hiring" "data engineer"',
    '"hiring for my team" "data engineer"',

    # 2. Hiring Manager & Leadership Roles for Data Teams
    '"hiring" "Engineering Manager" "data"',
    '"hiring" "Software Development Manager" "data"',
    '"hiring" "SDM" "data engineer"',
    '"hiring" "Head of Data"',
    '"hiring" "Director of Data"',
    '"hiring" "Director of Engineering" "data"',
    '"hiring" "Data Engineering Lead"',
    '"hiring" "Lead Data Engineer"',

    # 3. Top Tier Companies & Decision Maker Hiring Streams (Amazon, Google, JPMorgan, Maersk, etc.)
    '"Amazon" "my team is hiring" "data"',
    '"AWS" "my team is hiring" "data"',
    '"Google" "my team is hiring" "data"',
    '"JPMorgan" "my team is hiring" "data"',
    '"Microsoft" "my team is hiring" "data"',
    '"Maersk" "hiring" "data engineer"',
    '"Walmart" "my team is hiring" "data"',
    '"Goldman Sachs" "hiring" "data engineer"',
    '"Morgan Stanley" "hiring" "data engineer"',
    '"Barclays" "hiring" "data engineer"',
    '"Flipkart" "hiring" "data engineer"',
    '"Swiggy" "hiring" "data engineer"',
    '"Zomato" "hiring" "data engineer"',
    '"Paytm" "hiring" "data engineer"',
    '"PhonePe" "hiring" "data engineer"',
    '"Uber" "hiring" "data engineer"',

    # 4. Core Data Engineering Roles & Hiring Announcements
    '"hiring" "data engineer"',
    '"looking for" "data engineer"',
    '"we are hiring" "data engineer"',
    '"openings" "data engineer"',
    '"opportunity for" "data engineer"',
    '"open roles" "data engineer"',
    '"we are looking for" "data engineer"',
    '"immediate requirement" "data engineer"',
    '"urgent opening" "data engineer"',

    # 5. Key Tech Stacks (PySpark, Databricks, Snowflake, Cloud Data, Airflow, dbt)
    '"hiring" "pyspark"',
    '"hiring" "databricks"',
    '"hiring" "aws data engineer"',
    '"hiring" "azure data engineer"',
    '"hiring" "gcp data engineer"',
    '"hiring" "snowflake" "data engineer"',
    '"hiring" "etl developer"',
    '"looking for" "pyspark"',
    '"hiring" "big data engineer"',
    '"hiring" "sql" "python" "data"',
    '"hiring" "dbt" "data engineer"',
    '"hiring" "kafka" "data engineer"',
    '"hiring" "airflow" "data engineer"',
    '"hiring" "fabric" "data"',
    '"hiring" "lakehouse"',

    # 6. Urgency, Immediate Joiners & Notice Period Signals
    '"data engineer" "immediate joiner"',
    '"data engineer" "notice period"',
    '"data engineering" "openings"',
    '"data engineer" "0-15 days notice"',
    '"data engineer" "30 days notice"',

    # 7. Specialized & Senior Roles
    '"hiring" "senior data engineer"',
    '"hiring" "data architect"',
    '"hiring" "analytics engineer"',
    '"hiring" "data platform engineer"',

    # 8. Geo-Targeted Indian Tech Hubs
    '"data engineer" "bengaluru" "hiring"',
    '"data engineer" "hyderabad" "hiring"',
    '"data engineer" "pune" "hiring"',
    '"data engineer" "gurugram" "hiring"',
    '"data engineer" "noida" "hiring"',
    '"data engineer" "remote" "hiring"',
]


def init_liked_posts_csv():
    """Initializes the CSV file for tracking liked posts if it does not exist."""
    if not os.path.isfile(LIKED_POSTS_CSV):
        with open(LIKED_POSTS_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Date", "Post ID / URN", "Author", "Search Query", "Snippet Preview", "Post URL"])


def load_previously_liked_ids() -> set:
    """Loads all post IDs/URNs that were already liked in past runs."""
    init_liked_posts_csv()
    liked_ids = set()
    try:
        with open(LIKED_POSTS_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                post_id = (row.get("Post ID / URN") or "").strip()
                if post_id:
                    liked_ids.add(post_id)
    except Exception as e:
        logger.warning(f"Could not load liked posts CSV: {e}")
    return liked_ids


def record_liked_post(post_id: str, author: str, query: str, snippet: str, url: str):
    """Appends a newly liked post record to liked_posts.csv."""
    init_liked_posts_csv()
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(LIKED_POSTS_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([now_str, post_id, author, query, snippet[:100], url])
    except Exception as e:
        logger.warning(f"Could not write to liked posts CSV: {e}")


def build_content_search_url(query: str, freshness: str = "past-24h", page: int = 1) -> str:
    """
    Builds the LinkedIn search URL for Posts / Content.
    freshness: 'past-24h' or 'past-week'
    """
    base = "https://www.linkedin.com/search/results/content/?"
    params = {
        "keywords": query,
        "origin": "GLOBAL_SEARCH_HEADER",
        "sortBy": '"date_posted"',
    }
    if freshness == "past-24h":
        params["datePosted"] = '"past-24h"'
    elif freshness == "past-week":
        params["datePosted"] = '"past-week"'

    if page > 1:
        params["page"] = str(page)

    query_string = urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    return base + query_string


def extract_posts_and_like_buttons(driver: WebDriver) -> list:
    """
    Extracts all actionable post units from the page, supporting both
    LinkedIn's latest modern content layout and the classic feed layout.
    """
    items = []

    # Strategy 1: Modern Layout (Reaction buttons by aria-label)
    modern_buttons = driver.find_elements(
        By.XPATH,
        "//button[contains(@aria-label, 'Reaction button state:') or contains(@aria-label, 'reaction') or .//svg[@id='thumbs-up-outline-small' or @id='thumbs-up-small']]"
    )

    for btn in modern_buttons:
        try:
            if not btn.is_displayed():
                continue

            aria_lbl = (btn.get_attribute("aria-label") or "").lower()
            is_liked = "no reaction" not in aria_lbl and aria_lbl != ""

            # Locate post container (common ancestor with control menu or expandable box)
            author = "Unknown"
            author_url = ""
            author_headline = ""
            snippet = ""
            post_id = ""
            post_url = ""

            try:
                container = btn.find_element(
                    By.XPATH,
                    "./ancestor::div[starts-with(@id, 'expanded') or .//button[contains(@aria-label, 'Open control menu for post by')] or .//*[@data-testid='expandable-text-box']][1]"
                )
            except Exception:
                container = None

            if container:
                # Author extraction
                try:
                    ctrl_menu = container.find_element(By.XPATH, ".//button[contains(@aria-label, 'Open control menu for post by')]")
                    m = re.search(r'post by (.*)', ctrl_menu.get_attribute("aria-label") or "", re.IGNORECASE)
                    if m:
                        author = m.group(1).strip()
                except Exception:
                    pass

                # Profile URL & Headline
                try:
                    a_elems = container.find_elements(By.XPATH, ".//a[contains(@href, '/in/') and not(contains(@href, '/overlay/'))]")
                    if a_elems:
                        author_url = a_elems[0].get_attribute("href") or ""
                        if author == "Unknown":
                            a_txt = a_elems[0].text.strip()
                            if a_txt:
                                author = a_txt.split("\n")[0].strip()
                except Exception:
                    pass

                try:
                    sub_desc = container.find_elements(
                        By.XPATH,
                        ".//span[contains(@class, 'update-components-actor__sub-description')] | "
                        ".//div[contains(@class, 'update-components-actor__meta')]//span[contains(@class, 'visually-hidden')] | "
                        ".//p[contains(@class, 'update-components-actor__description')]"
                    )
                    if sub_desc:
                        author_headline = sub_desc[0].text.strip()
                except Exception:
                    pass

                # Post text / snippet extraction
                try:
                    text_elem = container.find_element(By.XPATH, ".//*[@data-testid='expandable-text-box']")
                    txt = text_elem.text.strip()
                    if txt and txt != author:
                        snippet = re.sub(r'\s+', ' ', txt).strip()
                except Exception:
                    pass

                if not snippet:
                    try:
                        text_blocks = container.find_elements(
                            By.XPATH,
                            ".//div[contains(@class, 'update-components-text')] | "
                            ".//div[contains(@class, 'feed-shared-text')] | "
                            ".//span[@dir='ltr']"
                        )
                        for tb in text_blocks:
                            t = tb.text.strip()
                            if len(t) > 25 and t != author and not t.startswith("View hashtag"):
                                snippet = re.sub(r'\s+', ' ', t).strip()
                                break
                    except Exception:
                        pass

                if not snippet:
                    try:
                        paras = container.find_elements(By.XPATH, ".//p | .//span")
                        for p in paras:
                            t = p.text.strip()
                            if len(t) > 25 and t != author and not t.startswith("View hashtag"):
                                snippet = re.sub(r'\s+', ' ', t).strip()
                                break
                    except Exception:
                        pass

                if not snippet:
                    try:
                        raw_c = getattr(container, "text", "") or ""
                        if len(raw_c.strip()) > 35:
                            snippet = re.sub(r'\s+', ' ', raw_c).strip()
                    except Exception:
                        pass

                # Post link / URN
                try:
                    links = container.find_elements(By.XPATH, ".//a[contains(@href, '/feed/update/') or contains(@href, '/posts/')]")
                    if links:
                        post_url = links[0].get_attribute("href")
                        m_urn = re.search(r'(urn:li:[^/?]+)', post_url)
                        if m_urn:
                            post_id = m_urn.group(1)
                except Exception:
                    pass

            if not post_id:
                # Generate unique hash key from author + snippet
                clean_snippet_key = re.sub(r'\W+', '', snippet[:40])
                post_id = f"{author}_{clean_snippet_key}"

            items.append({
                "button": btn,
                "is_liked": is_liked,
                "author": author,
                "author_url": author_url,
                "author_headline": author_headline,
                "snippet": snippet,
                "post_id": post_id,
                "url": post_url,
            })
        except Exception:
            continue

    seen_ids = set(it["post_id"] for it in items)

    # Strategy 2: Classic Layout
    classic_cards = driver.find_elements(
        By.XPATH,
        "//div[contains(@class, 'feed-shared-update-v2') or contains(@data-urn, 'urn:li:activity') or contains(@class, 'fie-impression-container')]"
    )
    for card in classic_cards:
        try:
            if not card.is_displayed():
                continue

            btn = None
            for loc in [
                ".//button[contains(@class, 'react-button__trigger')]",
                ".//button[contains(@aria-label, 'React Like') or contains(@aria-label, 'Like') or contains(@aria-label, 'reaction')]",
                ".//button[contains(@class, 'reactions-react-button')]",
                ".//button[.//svg[@id='thumbs-up-outline-small' or @id='thumbs-up-small']]",
            ]:
                b_elems = card.find_elements(By.XPATH, loc)
                if b_elems and b_elems[0].is_displayed():
                    btn = b_elems[0]
                    break

            if not btn:
                continue

            aria_pressed = (btn.get_attribute("aria-pressed") or "").lower()
            btn_lbl = (btn.get_attribute("aria-label") or "").lower()
            is_liked = aria_pressed == "true" or "undo like" in btn_lbl or "unreact" in btn_lbl or ("reaction button state: like" in btn_lbl)

            author = "Unknown"
            author_url = ""
            author_headline = ""
            try:
                name_elem = card.find_element(By.XPATH, ".//span[contains(@class, 'feed-shared-actor__name')] | .//span[contains(@class, 'update-components-actor__name')]")
                author = name_elem.text.strip()
            except Exception:
                pass

            try:
                a_elems = card.find_elements(By.XPATH, ".//a[contains(@href, '/in/') and not(contains(@href, '/overlay/'))]")
                if a_elems:
                    author_url = a_elems[0].get_attribute("href") or ""
                    if author == "Unknown":
                        a_txt = a_elems[0].text.strip()
                        if a_txt:
                            author = a_txt.split("\n")[0].strip()
            except Exception:
                pass

            try:
                sub_desc = card.find_elements(
                    By.XPATH,
                    ".//span[contains(@class, 'feed-shared-actor__description')] | "
                    ".//span[contains(@class, 'update-components-actor__sub-description')]"
                )
                if sub_desc:
                    author_headline = sub_desc[0].text.strip()
            except Exception:
                pass

            snippet = ""
            try:
                text_elem = card.find_element(By.XPATH, ".//div[contains(@class, 'feed-shared-text')] | .//span[contains(@class, 'break-words')] | .//*[@data-testid='expandable-text-box']")
                snippet = re.sub(r'\s+', ' ', text_elem.text).strip()
            except Exception:
                pass

            post_id = card.get_attribute("data-urn") or f"{author}_{snippet[:30]}"
            post_url = f"https://www.linkedin.com/feed/update/{post_id}/" if "urn:li:" in post_id else ""

            if post_id not in seen_ids:
                seen_ids.add(post_id)
                items.append({
                    "button": btn,
                    "is_liked": is_liked,
                    "author": author,
                    "author_url": author_url,
                    "author_headline": author_headline,
                    "snippet": snippet,
                    "post_id": post_id,
                    "url": post_url,
                })
        except Exception:
            continue

    return items


def choose_reaction_type(snippet: str) -> str:
    """
    Selects an optimal reaction type based on post semantics:
    - PRAISE (Celebrate 👏): Team expansion, promotions, milestones, achievements
    - INTEREST (Insightful 💡): Tech architectures, platform insights, lakehouse discussions
    - EMPATHY (Support 🤝): Direct hiring, urgent openings, job opportunities
    - LIKE (Like 👍): Standard universal reaction
    """
    s_low = (snippet or "").lower()
    if any(k in s_low for k in ["congratulat", "promot", "milestone", "excited to announce", "proud to", "welcom", "thrilled"]):
        return "PRAISE"
    if any(k in s_low for k in ["architect", "databricks", "spark", "lakehouse", "infrastructure", "deep dive", "design"]):
        return "INTEREST"
    if any(k in s_low for k in ["urgent", "support", "opportunity", "immediate", "looking for"]):
        return "EMPATHY" if random.random() < 0.4 else "LIKE"

    # Natural organic weighting: 70% LIKE, 15% PRAISE, 10% INTEREST, 5% EMPATHY
    r = random.random()
    if r < 0.70:
        return "LIKE"
    elif r < 0.85:
        return "PRAISE"
    elif r < 0.95:
        return "INTEREST"
    else:
        return "EMPATHY"


def execute_like(driver: WebDriver, like_btn, snippet: str = "", enable_diversity: bool = True) -> tuple[bool, str]:
    """
    Clicks the reaction button safely via JS & Selenium with reaction diversity.
    Falls back gracefully to standard Like if popup menu is not available.
    """
    try:
        driver.execute_script("arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});", like_btn)
        time.sleep(0.3)

        reaction = choose_reaction_type(snippet) if enable_diversity else "LIKE"

        if reaction != "LIKE":
            try:
                from selenium.webdriver.common.action_chains import ActionChains
                ActionChains(driver).move_to_element(like_btn).pause(0.35).perform()
                time.sleep(0.3)

                rx_btns = driver.find_elements(
                    By.XPATH,
                    f"//button[@data-reaction-type='{reaction}' or contains(@aria-label, '{reaction.capitalize()}') or contains(@data-test-reactions-icon-type, '{reaction.lower()}')]"
                )
                if rx_btns and rx_btns[0].is_displayed():
                    driver.execute_script("arguments[0].click();", rx_btns[0])
                    time.sleep(0.8)
                    return True, reaction
            except Exception:
                pass

        try:
            like_btn.click()
        except Exception:
            driver.execute_script("arguments[0].click();", like_btn)
        time.sleep(0.8)
        return True, "LIKE"
    except Exception as e:
        logger.warning(f"Could not click Like button: {e}")
        return False, "NONE"


def dynamic_scroll_page(driver: WebDriver, direction: str = "down", amount: int = None, to_bottom: bool = False) -> bool:
    """
    Safely and dynamically scrolls the page or feed container without assuming document.body exists.
    Handles dynamic DOM states, lazy-loading triggers, and protects against JavascriptExceptions.
    Falls back gracefully to ActionChains keyboard emulation if DOM execution is unavailable.
    """
    try:
        script = """
            try {
                var doc = document.documentElement || document.body;
                if (!doc) return 0;
                if (arguments[0]) {
                    window.scrollTo(0, doc.scrollHeight || (window.innerHeight * 2));
                } else {
                    window.scrollBy(0, arguments[1]);
                }
                return doc.scrollHeight;
            } catch (e) {
                return 0;
            }
        """
        scroll_amt = 800 if direction == "down" else -350
        if amount is not None:
            scroll_amt = amount if direction == "down" else -abs(amount)
        driver.execute_script(script, to_bottom, scroll_amt)
        return True
    except Exception as e:
        logger.debug(f"Dynamic scroll exception safely caught: {e}")
        try:
            from selenium.webdriver.common.keys import Keys
            from selenium.webdriver.common.action_chains import ActionChains
            actions = ActionChains(driver)
            key = Keys.PAGE_DOWN if direction == "down" else Keys.PAGE_UP
            actions.send_keys(key).perform()
            return True
        except Exception:
            return False


NON_HIRING_PATTERNS = [
    r"excited to share that i",
    r"happy to share that i",
    r"thrilled to share",
    r"earned the",
    r"certified",
    r"certificate",
    r"started a new journey",
    r"started a new position",
    r"started as",
    r"open to work",
    r"looking for a job",
    r"looking for new opportunit",
    r"announcing our new website",
    r"officially live",
    r"collaboration opportunit",
]

POSITIVE_HIRING_SIGNALS = [
    r"we('?re|\s+are)\s+hiring",
    r"\bhiring\b",
    r"\bopenings?\b",
    r"\bvacanc(y|ies)\b",
    r"\brecruiting\b",
    r"my\s+team\s+is\s+hiring",
    r"join\s+(my|our|the)\s+team",
    r"growing\s+(my|our|the)\s+.*team",
    r"expanding\s+(my|our|the)\s+.*team",
    r"building\s+(a|the|our|my)\s+.*team",
    r"looking\s+for\s+.*to\s+join\s+(my|our)\s+team",
    r"i('?m|\s+am)\s+looking\s+for",
    r"i('?m|\s+am)\s+hiring",
    r"we('?re|\s+are)\s+growing",
    r"send\s+resume",
    r"share\s+(your\s+)?(resume|cv)",
    r"dm\s+me",
    r"reach\s+out\s+at",
    r"reach\s+out\s+to\s+me",
    r"connect\s+with\s+me",
    r"message\s+me",
    r"apply\s+at",
    r"job\s+description",
    r"looking\s+for\s+(a\s+)?(lead\s+)?(senior\s+)?(data|pyspark|etl|databricks|cloud)",
]

GEOGRAPHIC_EXCLUSIONS = [
    r"\bonsite\s+(in\s+)?(us|usa|tx|ca|ny|nj|chicago|dallas|austin|sunnyvale)\b",
    r"\bus\s+citizenship\s+required\b",
    r"\bw2\s+only\b",
    r"\bno\s+c2c\b",
    r"\bclearance\s+required\b",
]


def is_hiring_post(snippet: str) -> tuple[bool, str]:
    """Evaluates whether a post snippet indicates an actual hiring post."""
    if not snippet or not snippet.strip():
        return False, "Empty snippet (cannot verify hiring intent)"
    s_low = snippet.lower()

    for pat in NON_HIRING_PATTERNS:
        if re.search(pat, s_low):
            return False, f"Non-hiring/celebration pattern ('{pat}')"

    for pat in GEOGRAPHIC_EXCLUSIONS:
        if re.search(pat, s_low):
            return False, f"Out-of-region restriction ('{pat}')"

    has_positive = any(re.search(pat, s_low) for pat in POSITIVE_HIRING_SIGNALS)
    if not has_positive:
        return False, "No explicit hiring signal in snippet"

    return True, "Valid hiring post"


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
    Cadenced entropy pause simulator:
    - 75% natural pauses (1.5s - 3.5s)
    - 20% reading pauses (4.0s - 7.0s)
    - 5% micro-breaks (10.0s - 15.0s)
    - Every 40 likes: 'Pulse Rest' (45s - 75s) to dissipate reaction velocity counters.
    """
    if interaction_count > 0 and interaction_count % 40 == 0:
        rest_sec = random.uniform(45.0, 75.0)
        logger.info(f"⏳ [Smart Pulse Rest] Liked 40 posts. Resting {rest_sec:.1f}s to maintain organic human footprint...")
        time.sleep(rest_sec)
        return

    r = random.random()
    if r < 0.75:
        delay = random.uniform(base_min, base_max)
    elif r < 0.95:
        delay = random.uniform(4.0, 7.0)
    else:
        delay = random.uniform(10.0, 15.0)
        logger.info(f"  (Taking natural human pause: {delay:.1f}s)")
    time.sleep(delay)


def engage_with_hiring_posts(driver: WebDriver, config: dict, max_likes_override: int = None) -> int:
    """
    Searches LinkedIn for fresh posts containing hiring keywords in Data Engineering,
    filters for genuine hiring announcements, and likes them to build network presence.
    Zero Commercial Use Limit applies to Content Search, supporting high-throughput engagement.
    """
    engagement_cfg = config.get("engagement", {})
    queries = engagement_cfg.get("post_search_queries", DEFAULT_QUERIES)
    raw_max = max_likes_override if max_likes_override is not None else engagement_cfg.get("max_likes_per_run")
    max_likes = raw_max if raw_max is not None else 300
    configured_freshness = engagement_cfg.get("freshness", "past-24h")
    # Multi-Stage Freshness Cascade: past-24h -> past-week -> past-month
    if configured_freshness == "past-24h":
        freshness_stages = [
            ("Stage 1: Past 24 Hours", "past-24h"),
            ("Stage 2: Past Week", "past-week"),
            ("Stage 3: Past Month", "past-month"),
        ]
    elif configured_freshness == "past-week":
        freshness_stages = [
            ("Stage 1: Past Week", "past-week"),
            ("Stage 2: Past Month", "past-month"),
        ]
    else:
        freshness_stages = [
            (f"Single Stage: {configured_freshness}", configured_freshness)
        ]

    pause_min = engagement_cfg.get("pause_min_sec", 1.5)
    pause_max = engagement_cfg.get("pause_max_sec", 3.5)
    max_pages_per_query = engagement_cfg.get("max_pages_per_query", 8)

    previously_liked = load_previously_liked_ids()
    total_liked_this_run = 0

    target_str = f"{max_likes} Likes" if max_likes else "250 Likes (Default)"
    logger.info("==================================================")
    logger.info(f"   STARTING LINKEDIN POST ENGAGEMENT (Target: {target_str})")
    logger.info(f"   Multi-Stage Cascade: {len(freshness_stages)} Stages | Max Pages/Query: {max_pages_per_query} | Zero-CUL")
    logger.info(f"   Pause: {pause_min}s - {pause_max}s | Pulse Rest: every 40 likes")
    logger.info("==================================================")

    max_scroll_batches = max_pages_per_query if max_pages_per_query is not None else 8

    for stage_name, stage_freshness in freshness_stages:
        if max_likes and total_liked_this_run >= max_likes:
            break

        logger.info(f"\n==================================================")
        logger.info(f"   >>> [{stage_name}] SEARCHING POSTS (Freshness: {stage_freshness}) <<<")
        logger.info(f"   Current Progress: {total_liked_this_run}/{max_likes} Likes")
        logger.info(f"==================================================")

        last_recycled_count = 0

        for q_idx, query in enumerate(queries, 1):
            if max_likes and total_liked_this_run >= max_likes:
                logger.info(f"★ Target goal of {max_likes} liked posts reached!")
                break

            # Safe Lifecycle Checkpoint: Recycle browser tab between queries to purge memory footprint
            # without severing active DOM WebElements mid-batch
            if total_liked_this_run > 0 and (total_liked_this_run - last_recycled_count >= 25 or q_idx % 4 == 0):
                recycle_browser_tab(driver)
                last_recycled_count = total_liked_this_run

            logger.info(f"\n[{q_idx}/{len(queries)}] Searching Posts Feed: \"{query}\" ({stage_freshness})")
            search_url = build_content_search_url(query, freshness=stage_freshness, page=1)
            loaded = safe_get(driver, search_url, timeout=35)
            if not loaded:
                recover_crashed_tab(driver)
                safe_get(driver, search_url, timeout=35)
            if check_for_linkedin_restrictions(driver):
                logger.warning("Terminating run early to protect your LinkedIn account.")
                return total_liked_this_run
            time.sleep(random.uniform(2.5, 3.5))

            seen_post_ids_this_query = set()
            consecutive_empty_batches = 0

            for batch in range(1, max_scroll_batches + 1):
                if max_likes and total_liked_this_run >= max_likes:
                    break

                # Scroll progressively to load subsequent posts in the continuous feed
                if batch > 1:
                    # Scroll to bottom of current feed dynamically to trigger AJAX load
                    dynamic_scroll_page(driver, to_bottom=True)
                    time.sleep(random.uniform(1.2, 1.8))

                    # Check for and click any "Show more results" button if feed has paused
                    try:
                        load_more_btns = driver.find_elements(
                            By.XPATH,
                            "//button[contains(@class, 'scaffold-finite-scroll__load-button') or contains(., 'Show more results') or contains(., 'See more results')]"
                        )
                        for lmb in load_more_btns:
                            if lmb.is_displayed():
                                driver.execute_script("arguments[0].click();", lmb)
                                time.sleep(1.5)
                                break
                    except Exception:
                        pass

                    # Additional gentle scroll step
                    dynamic_scroll_page(driver, direction="down", amount=800)
                    time.sleep(random.uniform(0.8, 1.3))
                else:
                    for _ in range(2):
                        dynamic_scroll_page(driver, direction="down", amount=800)
                        time.sleep(random.uniform(0.5, 0.8))

                post_items = extract_posts_and_like_buttons(driver)
                if not post_items:
                    consecutive_empty_batches += 1
                    if consecutive_empty_batches >= 3:
                        logger.info(f"Feed exhausted for query '{query}'. Advancing to next search...")
                        break
                    continue

                # Identify posts that haven't been processed in this feed session
                new_batch_posts = [p for p in post_items if p["post_id"] not in seen_post_ids_this_query]
                if not new_batch_posts:
                    consecutive_empty_batches += 1
                    # Nudge scroll before declaring bottom
                    dynamic_scroll_page(driver, direction="up", amount=350)
                    time.sleep(0.4)
                    dynamic_scroll_page(driver, to_bottom=True)
                    time.sleep(1.2)
                    if consecutive_empty_batches >= 3:
                        logger.info(f"Feed reached bottom for query '{query}'. Advancing to next search...")
                        break
                    continue

                consecutive_empty_batches = 0
                logger.info(f"Feed Batch {batch}/{max_scroll_batches}: Found {len(new_batch_posts)} new posts (Total rendered: {len(post_items)}).")

                for post_idx, item in enumerate(new_batch_posts, 1):
                    if max_likes and total_liked_this_run >= max_likes:
                        break

                    try:
                        post_id = item["post_id"]
                        seen_post_ids_this_query.add(post_id)
                        author = item["author"]
                        snippet = item["snippet"]

                        # Skip if already liked in past runs or already active in UI
                        if post_id in previously_liked:
                            logger.info(f"  [Skip Post] {author}: Already liked in previous run")
                            continue
                        if item["is_liked"]:
                            logger.info(f"  [Skip Post] {author}: Already reacted in LinkedIn UI")
                            continue

                        # Filter for genuine hiring intent
                        is_hiring, reason = is_hiring_post(snippet)
                        if not is_hiring:
                            logger.info(f"  [Skip Post] {author}: {reason}")
                            continue

                        # Execute like with reaction diversity
                        btn = item["button"]
                        success, reaction_type = execute_like(driver, btn, snippet=snippet, enable_diversity=True)
                        if success:
                            total_liked_this_run += 1
                            previously_liked.add(post_id)
                            record_liked_post(post_id, author, query, snippet, item["url"])
                            extract_and_record_hot_lead(author, query, snippet, item["url"])

                            # Record post author into DuckDB CRM
                            author_url = item.get("author_url", "")
                            author_headline = item.get("author_headline", "")
                            if author_url:
                                try:
                                    from crm_db import upsert_person, record_interaction, extract_clean_slug
                                    author_slug = extract_clean_slug(author_url)
                                    if author_slug and author_slug not in {"me", "unavailable"} and not author_slug.startswith("unavailable"):
                                        upsert_person(
                                            slug=author_slug,
                                            name=author,
                                            headline=author_headline,
                                            profile_url=author_url,
                                            relationship_status="FEED_LEAD",
                                            notes=f"Discovered via hiring post: {query[:50]}"
                                        )
                                        record_interaction(
                                            slug=author_slug,
                                            interaction_type="LIKE_POST",
                                            context_url=item.get("url") or author_url,
                                            details=f"Reacted {reaction_type} to: {snippet[:80]}"
                                        )
                                        logger.info(f"  ★ [CRM LEAD SAVED] {author} ({author_headline or 'Author'}) -> DuckDB")
                                except Exception as crm_err:
                                    logger.debug(f"CRM lead record error: {crm_err}")

                            rx_icon = "👏" if reaction_type == "PRAISE" else ("💡" if reaction_type == "INTEREST" else ("🤝" if reaction_type == "EMPATHY" else "👍"))
                            preview = snippet[:85] + ("..." if len(snippet) > 85 else "")
                            count_str = f"{total_liked_this_run}/{max_likes}" if max_likes else f"{total_liked_this_run}"
                            logger.info(
                                f"  ★ REACTED {rx_icon} ({reaction_type}) ({count_str}) | "
                                f"Author: {author} | "
                                f"Post: \"{preview or author}\""
                            )

                            smart_human_pause(total_liked_this_run, pause_min, pause_max)
                    except Exception as e:
                        logger.debug(f"Error liking post {post_idx}: {e}")
                        continue

    logger.info("==================================================")
    logger.info(f"Engagement Complete: Successfully liked {total_liked_this_run} hiring posts.")
    logger.info(f"Saved history to: {LIKED_POSTS_CSV}")
    logger.info("==================================================")
    return total_liked_this_run
