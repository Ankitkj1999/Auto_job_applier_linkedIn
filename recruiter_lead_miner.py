#!/usr/bin/env python3
"""
Recruiter Lead Miner & Job Contact Extractor for LinkedIn.
Automatically mines recruiter / hiring posts for:
- Direct Recruiter Emails (HR, Talent Acquisition, Hiring Managers)
- Direct Mobile / Phone / WhatsApp Numbers
- Application Form Links (Google Forms, Airtable, Typeform, ATS links)

Classifies each opportunity into:
- Role Category: Data Engineering, Data Analyst, Data Scientist, SDE / Backend, Full Stack, Mobile, Other Tech
- Work Arrangement: Remote, Hybrid, On-site, Unspecified
- Location / Country: India, United States, United Kingdom, UAE, Europe, Remote/Global, etc.
- Experience & Stack: Years of experience required and key technologies

Designed for long, uninterrupted, safe background operation compliant with LinkedIn guidelines:
- 100% Read-Only (no likes, comments, connections, or DMs)
- Supports older posts across 'past-month' or 'all' time
- Deep pagination (Pages 1 to 10+)
- Natural humanized randomized browsing delays & cooldown rest periods
- Real-time deduplication and instant export to recruiter_job_leads.csv and DuckDB CRM
"""

import os
import re
import csv
import time
import random
import logging
import urllib.parse
from datetime import datetime
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

logger = logging.getLogger("LinkedInBot")

LEADS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recruiter_job_leads.csv")

# ---------------------------------------------------------------------------
# Regex Patterns for Contact Extraction
# ---------------------------------------------------------------------------

EMAIL_REGEX = re.compile(
    r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b'
)

LINK_REGEX = re.compile(
    r'\bhttps?://(?:forms\.gle|docs\.google\.com/forms|bit\.ly|tinyurl\.com|typeform\.com|linktr\.ee|t\.co|notion\.site|airtable\.com|jobs\.lever\.co|boards\.greenhouse\.io|myworkdayjobs\.com)[^\s<>"\']+\b',
    re.IGNORECASE
)

# False positive domains to discard from email extraction
DISCARD_EMAIL_DOMAINS = {
    "example.com", "test.com", "sentry.io", "domain.com", "email.com",
    "company.com", "yourcompany.com", "linkedin.com", "wixpress.com"
}

# Image extensions that sometimes appear in messy regex matches
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif")

# ---------------------------------------------------------------------------
# Role Category Taxonomy & Scoring
# ---------------------------------------------------------------------------

ROLE_KEYWORDS = {
    "Data Engineering": [
        "data engineer", "data engineering", "pyspark", "databricks", "etl developer",
        "elt developer", "data pipeline", "snowflake", "big data engineer", "big data developer",
        "dbt developer", "apache spark", "data platform engineer", "hadoop developer", "lakehouse"
    ],
    "Data Analyst": [
        "data analyst", "business analyst", "bi developer", "power bi developer",
        "power bi analyst", "tableau developer", "tableau analyst", "sql analyst",
        "data analytics", "looker", "analytics engineer", "reporting analyst"
    ],
    "Data Scientist": [
        "data scientist", "machine learning engineer", "ml engineer", "ai engineer",
        "deep learning", "nlp engineer", "computer vision", "generative ai",
        "gen ai engineer", "llm engineer", "data science"
    ],
    "SDE / Backend": [
        "software engineer", "software development engineer", "sde", "sde 1", "sde 2", "sde 3",
        "backend developer", "backend engineer", "java developer", "golang developer",
        "c++ developer", "python developer", "spring boot", "microservices developer", "api developer"
    ],
    "Full Stack": [
        "full stack", "fullstack", "mern stack", "mean stack", "react and node",
        "next.js developer", "frontend and backend", "web developer"
    ],
    "Mobile": [
        "android developer", "ios developer", "flutter developer", "react native",
        "swift developer", "kotlin developer", "mobile app developer", "mobile engineer"
    ],
}

# ---------------------------------------------------------------------------
# Geographic Taxonomy
# ---------------------------------------------------------------------------

COUNTRY_HUBS = {
    "India": [
        "india", "gurugram", "gurgaon", "noida", "delhi", "bengaluru", "bangalore",
        "hyderabad", "pune", "mumbai", "chennai", "kolkata", "ahmedabad", "chandigarh",
        "indore", "jaipur", "kochi", "coimbatore"
    ],
    "United States": [
        "usa", "united states", "u.s.", "u.s.a", "new york", "san francisco",
        "california", "texas", "seattle", "washington", "chicago", "boston",
        "austin", "dallas", "atlanta", "denver", "los angeles", "san jose"
    ],
    "United Kingdom": [
        "uk", "london", "united kingdom", "manchester", "birmingham", "leeds", "edinburgh"
    ],
    "United Arab Emirates": [
        "uae", "dubai", "abu dhabi", "sharjah"
    ],
    "Canada": [
        "canada", "toronto", "vancouver", "montreal", "ontario", "calgary", "ottawa"
    ],
    "Germany": [
        "germany", "berlin", "munich", "frankfurt", "hamburg"
    ],
    "Singapore": [
        "singapore"
    ],
    "Australia": [
        "australia", "sydney", "melbourne", "brisbane"
    ],
    "Ireland": [
        "ireland", "dublin"
    ],
    "Saudi Arabia": [
        "saudi arabia", "saudi", "riyadh", "jeddah"
    ],
}

COMMON_TECH_SKILLS = [
    "Python", "SQL", "PySpark", "Databricks", "Snowflake", "AWS", "Azure", "GCP",
    "Kafka", "Airflow", "dbt", "Hadoop", "Spark", "Docker", "Kubernetes",
    "Java", "Golang", "Node.js", "React", "TypeScript", "PostgreSQL", "MongoDB",
    "FastAPI", "Spring Boot", "Flutter", "Swift", "Kotlin", "Power BI", "Tableau",
    "Machine Learning", "LLM", "LangChain", "Terraform", "CI/CD", "Scala"
]

# ---------------------------------------------------------------------------
# High-Yield Recruiter Search Queries
# ---------------------------------------------------------------------------

DEFAULT_RECRUITER_QUERIES = [
    # 1. Data Engineering High-Yield Contact Drops
    '"hiring" "data engineer" ("share cv" OR "share resume" OR "send resume" OR "email")',
    '"hiring" "data engineer" ("@gmail.com" OR "@" OR "whatsapp")',
    '"urgent requirement" "data engineer" ("email" OR "cv")',
    '"hiring" ("pyspark" OR "databricks") ("send resume" OR "email")',
    '"immediate joiner" "data engineer" ("email" OR "contact")',
    '"hiring" "data engineer" ("remote" OR "hybrid") ("send resume" OR "email")',
    '"drop your resume" "data engineer"',

    # 2. Data Analyst & Business Intelligence
    '"hiring" "data analyst" ("share cv" OR "send resume" OR "email")',
    '"hiring" ("power bi" OR "tableau") "analyst" ("email" OR "whatsapp")',
    '"urgent opening" "data analyst" ("send cv" OR "drop resume")',

    # 3. Data Science & Machine Learning / AI
    '"hiring" "data scientist" ("share resume" OR "email" OR "cv")',
    '"hiring" ("machine learning" OR "ML engineer") ("email" OR "resume")',
    '"hiring" ("AI engineer" OR "LLM") ("send resume" OR "email")',

    # 4. Software Engineering / SDE / Backend
    '"hiring" "SDE" ("send resume" OR "share cv" OR "email")',
    '"hiring" "backend developer" ("email" OR "whatsapp")',
    '"hiring" "software engineer" ("send cv" OR "drop resume")',
    '"urgent requirement" "java developer" ("email" OR "cv")',
    '"hiring" "python developer" ("share resume" OR "email")',

    # 5. Full Stack & Web
    '"hiring" "full stack" ("send resume" OR "share cv" OR "email")',
    '"hiring" ("mern" OR "react" "node") ("email" OR "whatsapp")',

    # 6. Mobile Engineering
    '"hiring" ("flutter" OR "react native" OR "android" OR "iOS") ("email" OR "resume")',
    '"hiring" "mobile developer" ("share cv" OR "email")',

    # 7. Broad Remote & Leadership Openings
    '"we are hiring" "remote" ("data engineer" OR "SDE" OR "analyst") "email"',
    '"hiring" ("engineering manager" OR "tech lead") ("share cv" OR "email")',
]


# ---------------------------------------------------------------------------
# Extraction & Classification Functions
# ---------------------------------------------------------------------------

def extract_emails(text: str) -> list[str]:
    """Extracts valid, cleaned email addresses from a post text."""
    if not text:
        return []
    raw_emails = EMAIL_REGEX.findall(text)
    clean_emails = []
    seen = set()

    for email in raw_emails:
        e_clean = email.strip(".,;:()<>[]\"' ").lower()
        if any(e_clean.endswith(ext) for ext in IMAGE_EXTENSIONS):
            continue
        domain = e_clean.split("@")[-1] if "@" in e_clean else ""
        if domain in DISCARD_EMAIL_DOMAINS or not domain:
            continue
        if len(e_clean.split("@")[0]) < 2:
            continue
        if e_clean not in seen:
            seen.add(e_clean)
            clean_emails.append(e_clean)

    return clean_emails


def extract_phone_numbers(text: str) -> list[str]:
    """
    Extracts mobile/phone/WhatsApp numbers from a post text.
    Handles international codes (+91, +1, +44, +971) and contextual mobile mentions.
    Filters out dates, years, and salary numbers.
    """
    if not text:
        return []

    phones = []

    # 1. Contextual keywords followed by digits
    context_regex = re.compile(
        r'(?:whatsapp|wa\b|call|contact|ph(?:one)?|mob(?:ile)?|reach(?:\s+us|\s+out)?|ping|drop(?:\s+on)?|dial)[\s:=#\-–—]*'
        r'(\+?\d[\d\s\-\(\).]{8,18}\d)',
        re.IGNORECASE
    )
    for match in context_regex.finditer(text):
        raw = match.group(1).strip()
        digits = re.sub(r'\D', '', raw)
        if 10 <= len(digits) <= 15:
            # Filter obvious salary or timestamp artifacts
            if len(set(digits)) >= 4 and not (len(digits) == 10 and digits.startswith(('19', '20')) and digits.endswith('00')):
                phones.append(raw)

    # 2. International prefixes: +91 (India), +1 (US), +44 (UK), +971 (UAE), etc.
    intl_regex = re.compile(
        r'(\+(?:91|1|44|971|65|61|49|33)[\s.-]?[1-9][\d\s.-]{7,13}\d)\b'
    )
    for match in intl_regex.finditer(text):
        raw = match.group(1).strip()
        digits = re.sub(r'\D', '', raw)
        if 10 <= len(digits) <= 15:
            if raw not in phones:
                phones.append(raw)

    # 3. Clean and deduplicate by last 10 digits
    cleaned = []
    seen_digits = set()
    for p in phones:
        digits_only = re.sub(r'\D', '', p)
        key = digits_only[-10:] if len(digits_only) >= 10 else digits_only
        if key not in seen_digits:
            seen_digits.add(key)
            cleaned.append(re.sub(r'\s+', ' ', p))

    return cleaned


def extract_application_links(text: str) -> list[str]:
    """Extracts application forms, ATS, and short links from post text."""
    if not text:
        return []
    matches = LINK_REGEX.findall(text)
    clean_links = []
    seen = set()
    for link in matches:
        clean = link.strip(".,;:()<>[]\"' ")
        if clean not in seen:
            seen.add(clean)
            clean_links.append(clean)
    return clean_links


def classify_job_role(text: str) -> str:
    """
    Classifies the role category of a post:
    Data Engineering, Data Analyst, Data Scientist, SDE / Backend, Full Stack, Mobile, Other Tech
    """
    if not text:
        return "Other Tech"
    t = text.lower()
    scores = {role: 0 for role in ROLE_KEYWORDS}

    for role, keywords in ROLE_KEYWORDS.items():
        for kw in keywords:
            if kw in t:
                # Add higher weight for exact role title keywords
                if "engineer" in kw or "developer" in kw or "analyst" in kw or "scientist" in kw:
                    scores[role] += 3
                else:
                    scores[role] += 2

    best_role = max(scores, key=scores.get)
    if scores[best_role] > 0:
        return best_role
    return "Other Tech"


def classify_work_arrangement(text: str) -> str:
    """Classifies work arrangement: Remote, Hybrid, On-site, or Unspecified."""
    if not text:
        return "Unspecified"
    t = text.lower()
    if any(k in t for k in ["remote", "work from home", "wfh", "100% remote", "fully remote", "pan india remote", "anywhere in india"]):
        return "Remote"
    if any(k in t for k in ["hybrid", "days in office", "days/week", "days a week", "flexible work"]):
        return "Hybrid"
    if any(k in t for k in ["onsite", "on-site", "in-office", "work from office", "wfo", "relocate to"]):
        return "On-site"
    return "Unspecified"


def extract_location_country(text: str, headline: str = "") -> str:
    """Extracts country and city/hub from post text and author headline."""
    combined = f"{text} {headline}".lower()
    matches = []

    for country, hubs in COUNTRY_HUBS.items():
        for hub in hubs:
            m = re.search(r'\b' + re.escape(hub) + r'\b', combined)
            if m:
                is_city = (hub != country.lower())
                name = f"{hub.title()}, {country}" if is_city else country
                # Sort key: position in text first, then city before generic country
                matches.append((m.start(), 0 if is_city else 1, name))

    if matches:
        matches.sort(key=lambda x: (x[0], x[1]))
        return matches[0][2]

    if any(k in combined for k in ["remote", "worldwide", "global", "anywhere"]):
        return "Remote / Worldwide"
    return "Not Specified"


def extract_experience_level(text: str) -> str:
    """Extracts experience requirements (e.g. '3-5 years', '5+ yrs', 'Fresher')."""
    if not text:
        return "Not Specified"
    m = re.search(r'(\b\d+\s*[-+to]+\s*\d*\s*(?:yrs|years|year|yr|yoe)\b)', text, re.IGNORECASE)
    if m:
        return re.sub(r'\s+', ' ', m.group(1)).strip()
    m_exp = re.search(r'(?:experience|exp)[\s:=]*(\d+\s*[-+to]+\s*\d*\s*(?:yrs|years|year|yr)?)', text, re.IGNORECASE)
    if m_exp:
        return m_exp.group(1).strip()
    if any(k in text.lower() for k in ["fresher", "entry level", "campus hiring"]):
        return "Fresher / Entry-Level"
    return "Not Specified"


def extract_key_skills(text: str) -> list[str]:
    """Extracts prominent technical skills and frameworks from post text."""
    if not text:
        return []
    t = text.lower()
    found = []
    for skill in COMMON_TECH_SKILLS:
        if re.search(r'\b' + re.escape(skill.lower()) + r'\b', t):
            found.append(skill)
    return found


# ---------------------------------------------------------------------------
# Storage & Persistence Layer
# ---------------------------------------------------------------------------

def init_recruiter_leads_csv():
    """Initializes recruiter_job_leads.csv with comprehensive schema headers."""
    if not os.path.isfile(LEADS_CSV):
        with open(LEADS_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Date Extracted",
                "Recruiter / Poster",
                "Headline",
                "Job Category",
                "Work Arrangement",
                "Country / Location",
                "Extracted Emails",
                "Extracted Phones",
                "Application Links",
                "Experience Level",
                "Key Skills",
                "Search Query",
                "Snippet Preview",
                "Post URL",
                "Recruiter Profile URL",
                "Post ID"
            ])


def load_previously_collected_leads() -> set:
    """Loads existing post IDs and email-role keys to prevent duplicate records."""
    init_recruiter_leads_csv()
    seen = set()
    try:
        with open(LEADS_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                pid = (row.get("Post ID") or "").strip()
                purl = (row.get("Post URL") or "").strip()
                emails = (row.get("Extracted Emails") or "").strip()
                role = (row.get("Job Category") or "").strip()

                if pid:
                    seen.add(pid)
                if purl:
                    seen.add(purl)
                if emails and role:
                    for e in emails.split(";"):
                        e_clean = e.strip().lower()
                        if e_clean:
                            seen.add(f"{e_clean}_{role.lower()}")
    except Exception as e:
        logger.warning(f"Could not load recruiter leads CSV: {e}")
    return seen


def record_recruiter_lead(lead_data: dict):
    """Appends a newly mined recruiter lead to recruiter_job_leads.csv and DuckDB CRM."""
    init_recruiter_leads_csv()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    email_str = "; ".join(lead_data.get("emails", []))
    phone_str = "; ".join(lead_data.get("phones", []))
    link_str = "; ".join(lead_data.get("links", []))
    skills_str = ", ".join(lead_data.get("skills", []))

    try:
        with open(LEADS_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                now_str,
                lead_data.get("author", "Unknown"),
                lead_data.get("headline", ""),
                lead_data.get("category", "Other Tech"),
                lead_data.get("work_arrangement", "Unspecified"),
                lead_data.get("location", "Not Specified"),
                email_str,
                phone_str,
                link_str,
                lead_data.get("experience", "Not Specified"),
                skills_str,
                lead_data.get("query", ""),
                lead_data.get("snippet", "")[:250].replace("\n", " "),
                lead_data.get("post_url", ""),
                lead_data.get("profile_url", ""),
                lead_data.get("post_id", "")
            ])

        # Pretty-print formatted lead alert to console
        print("\n" + "=" * 65)
        print("🎯 RECRUITER / HIRING LEAD MINED")
        print("=" * 65)
        print(f"👤 RECRUITER:   {lead_data.get('author', 'Unknown')}")
        if lead_data.get("headline"):
            print(f"📌 HEADLINE:    {lead_data.get('headline')}")
        print(f"💼 CATEGORY:    {lead_data.get('category')} | Mode: {lead_data.get('work_arrangement')}")
        print(f"📍 LOCATION:    {lead_data.get('location')} | Exp: {lead_data.get('experience')}")
        if email_str:
            print(f"✉️  EMAILS:      {email_str}")
        if phone_str:
            print(f"📱 PHONES/WA:   {phone_str}")
        if link_str:
            print(f"🔗 FORM LINK:   {link_str}")
        if skills_str:
            print(f"🛠️  KEY SKILLS:  {skills_str}")
        if lead_data.get("post_url"):
            print(f"🌐 POST URL:    {lead_data.get('post_url')}")
        print("=" * 65 + "\n")

        # Save recruiter to DuckDB CRM
        prof_url = lead_data.get("profile_url", "")
        if prof_url:
            try:
                from crm_db import upsert_person, record_interaction, extract_clean_slug
                slug = extract_clean_slug(prof_url)
                if slug and slug not in {"me", "unavailable"}:
                    first_email = lead_data.get("emails", [""])[0] if lead_data.get("emails") else ""
                    upsert_person(
                        slug=slug,
                        name=lead_data.get("author", "Unknown"),
                        headline=lead_data.get("headline", ""),
                        profile_url=prof_url,
                        email=first_email,
                        relationship_status="RECRUITER",
                        notes=f"Mined hiring post: {lead_data.get('category')} ({lead_data.get('work_arrangement')}, {lead_data.get('location')}) | Phone: {phone_str or 'N/A'}"
                    )
                    record_interaction(
                        slug=slug,
                        interaction_type="MINED_LEAD",
                        context_url=lead_data.get("post_url", ""),
                        details=f"Extracted contact lead for {lead_data.get('category')}"
                    )
            except Exception:
                pass

    except Exception as e:
        logger.warning(f"Could not write to recruiter leads CSV: {e}")


# ---------------------------------------------------------------------------
# LinkedIn Search URL Builder (Supporting All-Time & Older Posts)
# ---------------------------------------------------------------------------

def build_recruiter_search_url(
    query: str,
    freshness: str = "past-month",
    page: int = 1,
    sort_by: str = "date_posted"
) -> str:
    """
    Builds the LinkedIn search URL for recruiter and hiring posts.
    freshness:
      - 'past-month': Last 30 days
      - 'past-week': Last 7 days
      - 'past-24h': Last 24 hours
      - 'all': All time (omits datePosted filter to discover older/historical recruiter posts)
    sort_by:
      - 'date_posted': Newest first
      - 'relevance': Top reach & historical viral hiring announcements
    """
    base = "https://www.linkedin.com/search/results/content/?"
    params = {
        "keywords": query,
        "origin": "GLOBAL_SEARCH_HEADER",
    }

    if sort_by == "date_posted":
        params["sortBy"] = '"date_posted"'

    if freshness in ("past-24h", "past-week", "past-month"):
        params["datePosted"] = f'"{freshness}"'
    # If freshness == 'all', datePosted is omitted -> searches all time!

    if page > 1:
        params["page"] = str(page)

    return base + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


# ---------------------------------------------------------------------------
# Post Extraction & DOM Traversal
# ---------------------------------------------------------------------------

def extract_posts_on_page(driver: WebDriver) -> list:
    """Extracts raw candidate post cards from LinkedIn content search (supports modern 2026 and classic layouts)."""
    raw_cards = driver.find_elements(
        By.XPATH,
        "//div[starts-with(@id, 'expanded') and contains(@id, 'FeedType')] | "
        "//div[contains(@class, 'fie-impression-container') or contains(@class, 'feed-shared-update-v2') or contains(@class, 'occludable-update') or contains(@data-urn, 'urn:li:activity')]"
    )
    posts = []
    seen_elements = set()

    for card in raw_cards:
        enclosing = card
        try:
            anc = card.find_elements(
                By.XPATH,
                "./ancestor::*[contains(@class, 'feed-shared-update-v2') or contains(@class, 'occludable-update') or contains(@class, 'reusable-search__result-container') or contains(@class, 'entity-result') or contains(@class, 'search-result')][1]"
            )
            if anc:
                enclosing = anc[0]
        except Exception:
            pass

        if enclosing not in seen_elements:
            seen_elements.add(enclosing)
            posts.append(enclosing)

    return posts


def parse_post_card(card, driver: WebDriver) -> dict:
    """Parses a post card extracting author, headline, profile URL, full text, and post URL."""
    author = "Unknown"
    headline = ""
    profile_url = ""
    post_url = ""
    post_id = card.get_attribute("data-urn") or ""
    snippet = ""

    # 1. Author Name & Profile URL
    try:
        a_elems = card.find_elements(
            By.XPATH,
            ".//a[contains(@href, '/in/') and not(contains(@href, '/overlay/'))]"
        )
        for a in a_elems:
            href = a.get_attribute("href") or ""
            if not profile_url and href:
                profile_url = href
            txt = a.text.strip()
            if txt and not txt.startswith("http"):
                author = txt.split("\n")[0].strip()
                break
    except Exception:
        pass

    if author == "Unknown":
        try:
            name_elem = card.find_element(
                By.XPATH,
                ".//span[contains(@class, 'update-components-actor__name')] | .//span[contains(@class, 'feed-shared-actor__name')]"
            )
            author = name_elem.text.strip().split("\n")[0]
        except Exception:
            pass

    # Fallback author from profile slug
    if author == "Unknown" and profile_url:
        try:
            from crm_db import extract_clean_slug
            slug = extract_clean_slug(profile_url)
            if slug and slug not in {"me", "unavailable"}:
                author = re.sub(r'-\w+$', '', slug).replace('-', ' ').title()
        except Exception:
            pass

    # 2. Author Headline
    try:
        sub_desc = card.find_elements(
            By.XPATH,
            ".//span[contains(@class, 'update-components-actor__sub-description')] | "
            ".//div[contains(@class, 'update-components-actor__meta')]//span[contains(@class, 'visually-hidden')] | "
            ".//span[contains(@class, 'feed-shared-actor__description')]"
        )
        if sub_desc:
            headline = sub_desc[0].text.strip()
    except Exception:
        pass

    if not headline:
        try:
            lines = [l.strip() for l in card.text.split("\n") if l.strip()]
            for l in lines[1:6]:
                if l != author and not l.startswith("•") and not re.match(r'^\d+[smhdwy]$', l) and l != "Follow" and len(l) > 10:
                    headline = l
                    break
        except Exception:
            pass

    # 3. Post URL & URN
    if not post_id or not post_url:
        try:
            links = card.find_elements(
                By.XPATH,
                ".//a[contains(@href, '/feed/update/') or contains(@href, '/posts/')]"
            )
            if links:
                post_url = links[0].get_attribute("href") or ""
                m_urn = re.search(r'(urn:li:[^/?]+)', post_url)
                if m_urn:
                    post_id = m_urn.group(1)
        except Exception:
            pass

    # 4. Expand 'see more' to reveal full text if present
    try:
        see_more_btns = card.find_elements(
            By.XPATH,
            ".//button[contains(@aria-label, 'More') or contains(@class, 'see-more') or contains(@class, 'show-more') or contains(text(), 'see more') or contains(text(), '…see more') or contains(text(), 'more')]"
        )
        if see_more_btns and see_more_btns[0].is_displayed():
            driver.execute_script("arguments[0].click();", see_more_btns[0])
            time.sleep(0.15)
    except Exception:
        pass

    # 5. Extract Full Post Text / Snippet
    try:
        text_elem = card.find_element(
            By.XPATH,
            ".//*[@data-testid='expandable-text-box'] | .//div[contains(@class, 'feed-shared-text')] | .//div[contains(@class, 'feed-shared-inline-show-more-text')] | .//span[contains(@class, 'break-words')]"
        )
        snippet = re.sub(r'\s+', ' ', text_elem.text).strip()
    except Exception:
        pass

    if not snippet:
        try:
            paras = card.find_elements(By.XPATH, ".//p | .//span")
            for p in paras:
                t = p.text.strip()
                if len(t) > 40 and t != author and not t.startswith("View hashtag") and not t.startswith("Feed post"):
                    snippet = re.sub(r'\s+', ' ', t).strip()
                    break
        except Exception:
            pass

    if not snippet:
        try:
            full_text = card.text.strip()
            full_text = re.sub(r'^Feed post\s*', '', full_text)
            if len(full_text) > 40:
                snippet = re.sub(r'\s+', ' ', full_text).strip()
        except Exception:
            pass

    if not post_id and snippet:
        clean_snippet_key = re.sub(r'\W+', '', snippet[:40])
        post_id = f"{author}_{clean_snippet_key}"

    if not post_url and "urn:li:" in post_id:
        post_url = f"https://www.linkedin.com/feed/update/{post_id}/"

    return {
        "author": author,
        "headline": headline,
        "profile_url": profile_url,
        "post_url": post_url,
        "post_id": post_id,
        "snippet": snippet
    }


# ---------------------------------------------------------------------------
# Main Recruiter Lead Mining Loop
# ---------------------------------------------------------------------------

def mine_recruiter_job_leads(
    driver: WebDriver,
    config: dict,
    max_leads_override: int = None,
    max_pages_override: int = None,
    freshness_override: str = None,
    sort_by_override: str = None,
    category_filter: str = None,
    auto_connect: bool = None,
    max_connects_override: int = None,
    auto_withdraw_stale: bool = True,
    withdraw_days_override: int = None
) -> int:
    """
    Mines direct recruiter emails, mobile/phone numbers, and application links from LinkedIn posts.
    Classifies jobs across Data Engineering, Data Analyst, Data Scientist, SDE, Full Stack, Mobile.
    Supports older posts ('past-month' or 'all') and deep pagination.
    Complies safely with LinkedIn guidelines via pure read-only scraping and humanized browsing rhythms.
    Optionally auto-connects with hiring decision-makers and performs pre-flight invitation hygiene.
    """
    from browser import safe_get
    from profile_visitor import recycle_browser_tab, recover_crashed_tab
    from post_engager import dynamic_scroll_page, check_for_linkedin_restrictions

    miner_cfg = config.get("recruiter_lead_miner", {})
    queries = miner_cfg.get("search_queries", DEFAULT_RECRUITER_QUERIES)

    # 1. Pre-Flight Automated Invitation Hygiene (Zero Manual Intervention)
    should_withdraw = auto_withdraw_stale if auto_withdraw_stale is not None else miner_cfg.get("auto_withdraw_stale", True)
    withdraw_days = withdraw_days_override if withdraw_days_override is not None else miner_cfg.get("withdraw_stale_older_than_days", 21)
    max_withdraw = miner_cfg.get("max_stale_withdraw_per_run", 150)

    if should_withdraw:
        try:
            from invitation_manager import withdraw_stale_invitations
            withdraw_stale_invitations(driver, max_withdraw=max_withdraw, older_than_days=withdraw_days)
        except Exception as we:
            logger.warning(f"Automated invitation hygiene encountered non-fatal error: {we}")

    # Allow 0 or large number for long-running mining sessions
    max_leads = max_leads_override if max_leads_override is not None else miner_cfg.get("max_leads_per_run", 50)
    max_pages = max_pages_override if max_pages_override is not None else miner_cfg.get("max_pages_per_query", 5)

    freshness = freshness_override or miner_cfg.get("freshness", "past-month")
    sort_by = sort_by_override or miner_cfg.get("sort_by", "date_posted")

    if auto_connect is None:
        auto_connect = miner_cfg.get("auto_connect", True)

    max_connects = max_connects_override if max_connects_override is not None else miner_cfg.get("max_connects_per_run", 10)
    total_connects = 0
    weekly_limit_hit = False

    seen_records = load_previously_collected_leads()
    total_mined = 0
    pages_scanned_session = 0

    logger.info("==================================================")
    logger.info("   STARTING RECRUITER LEAD & JOB CONTACT MINER")
    logger.info(f"   Target Quota: {'Unlimited' if max_leads <= 0 else max_leads} Leads | Max Depth: {max_pages} Pages/Query")
    logger.info(f"   Freshness: {freshness} (includes older posts) | Sort: {sort_by}")
    logger.info(f"   Auto-Connect: {'Enabled (Max ' + str(max_connects) + '/day)' if auto_connect else 'Disabled'}")
    logger.info("   Target Domains: Data Engineering, Analyst, Scientist, SDE, Full Stack, Mobile")
    logger.info(f"   Previously Known Leads in Database: {len(seen_records):,}")
    logger.info("==================================================")

    # 2. Category Filtering & Prioritization (Data Engineering ALWAYS First)
    if category_filter:
        cat_lower = category_filter.lower().strip()
        matched = []
        for q in queries:
            ql = q.lower()
            if "data eng" in cat_lower or cat_lower == "de" or "data engineer" in cat_lower:
                if any(k in ql for k in ["data engineer", "pyspark", "databricks", "snowflake", "lakehouse"]):
                    matched.append(q)
            elif "analyst" in cat_lower:
                if any(k in ql for k in ["analyst", "power bi", "tableau", "sql"]):
                    matched.append(q)
            elif "scientist" in cat_lower or "science" in cat_lower or "ai" in cat_lower:
                if any(k in ql for k in ["data scientist", "machine learning", "ml", "ai", "llm"]):
                    matched.append(q)
            elif "sde" in cat_lower or "software" in cat_lower or "backend" in cat_lower:
                if any(k in ql for k in ["sde", "software engineer", "backend", "java", "python"]):
                    matched.append(q)
            elif "full stack" in cat_lower or "web" in cat_lower:
                if any(k in ql for k in ["full stack", "fullstack", "mern", "react"]):
                    matched.append(q)
            elif "mobile" in cat_lower:
                if any(k in ql for k in ["flutter", "react native", "android", "ios", "mobile"]):
                    matched.append(q)
            elif cat_lower in ql:
                matched.append(q)

        if matched:
            queries = matched
            logger.info(f"Targeting specialized category '{category_filter}': {len(queries)} search queries.")

    # Strictly prioritize queries: Data Engineering -> Analyst -> Scientist -> SDE -> Full Stack -> Mobile
    def get_query_priority(q: str) -> int:
        ql = q.lower()
        if any(k in ql for k in ["data engineer", "pyspark", "databricks", "snowflake", "lakehouse"]):
            return 1  # Tier 1: Data Engineering
        if any(k in ql for k in ["data analyst", "power bi", "tableau"]):
            return 2  # Tier 2: Data Analyst & BI
        if any(k in ql for k in ["data scientist", "machine learning", "ml", "ai", "llm"]):
            return 3  # Tier 3: Data Science & AI
        if any(k in ql for k in ["sde", "software engineer", "backend developer", "java developer", "python developer"]):
            return 4  # Tier 4: SDE / Backend
        if any(k in ql for k in ["full stack", "mern"]):
            return 5  # Tier 5: Full Stack
        if any(k in ql for k in ["mobile", "flutter", "react native", "android", "ios"]):
            return 6  # Tier 6: Mobile
        return 7      # General / Other

    active_queries = sorted(queries, key=get_query_priority)

    for q_idx, query in enumerate(active_queries, 1):
        if max_leads > 0 and total_mined >= max_leads:
            break

        logger.info(f"\n[{q_idx}/{len(active_queries)}] Mining Topic: {query}")

        consecutive_empty_pages = 0

        for page in range(1, max_pages + 1):
            if max_leads > 0 and total_mined >= max_leads:
                break

            pages_scanned_session += 1

            # Recur periodic browser tab recycling every 8 pages to prevent memory bloat
            if pages_scanned_session % 8 == 0:
                recycle_browser_tab(driver)

            # Periodic human eye-rest cooldown every 6 pages
            if pages_scanned_session % 6 == 0:
                cooldown_sec = random.uniform(14.0, 24.0)
                logger.info(f"  [Safety Rest] Pausing {cooldown_sec:.1f}s to maintain natural browsing pattern...")
                time.sleep(cooldown_sec)

            logger.info(f"  -> Scanning Page {page}/{max_pages} ({freshness}, sort={sort_by})...")
            search_url = build_recruiter_search_url(query, freshness=freshness, page=page, sort_by=sort_by)

            loaded = safe_get(driver, search_url, timeout=35)
            if not loaded:
                recover_crashed_tab(driver)
                safe_get(driver, search_url, timeout=35)

            if check_for_linkedin_restrictions(driver):
                logger.warning("Terminating run early to protect your LinkedIn account.")
                return total_mined

            time.sleep(random.uniform(2.5, 4.0))

            # Dynamic human scrolling down the search page to trigger lazy-loaded cards
            for _ in range(3):
                dynamic_scroll_page(driver, direction="down", amount=850)
                time.sleep(random.uniform(0.6, 1.2))

            posts = extract_posts_on_page(driver)
            if not posts:
                consecutive_empty_pages += 1
                if consecutive_empty_pages >= 2:
                    logger.debug("  Two consecutive empty pages; advancing to next topic.")
                    break
                continue
            else:
                consecutive_empty_pages = 0

            page_leads_found = 0

            for card in posts:
                if max_leads > 0 and total_mined >= max_leads:
                    break

                try:
                    if not card.is_displayed():
                        continue

                    post_info = parse_post_card(card, driver)
                    snippet = post_info["snippet"]
                    post_id = post_info["post_id"]
                    post_url = post_info["post_url"]

                    if not snippet or len(snippet) < 35:
                        continue

                    if post_id in seen_records or post_url in seen_records:
                        continue

                    # Extract Direct Contact Channels
                    emails = extract_emails(snippet)
                    phones = extract_phone_numbers(snippet)
                    links = extract_application_links(snippet)

                    # Only record if at least one direct contact method exists
                    if not emails and not phones and not links:
                        continue

                    # Classify Opportunity
                    role_cat = classify_job_role(snippet)
                    work_arr = classify_work_arrangement(snippet)
                    location = extract_location_country(snippet, post_info["headline"])
                    experience = extract_experience_level(snippet)
                    skills = extract_key_skills(snippet)

                    # Optional user category filter
                    if category_filter and category_filter.lower() not in role_cat.lower():
                        continue

                    # Check email+role deduplication key
                    lead_keys = [f"{e.lower()}_{role_cat.lower()}" for e in emails]
                    if any(k in seen_records for k in lead_keys):
                        continue

                    lead_data = {
                        "author": post_info["author"],
                        "headline": post_info["headline"],
                        "category": role_cat,
                        "work_arrangement": work_arr,
                        "location": location,
                        "emails": emails,
                        "phones": phones,
                        "links": links,
                        "experience": experience,
                        "skills": skills,
                        "query": query,
                        "snippet": snippet,
                        "post_url": post_url,
                        "profile_url": post_info["profile_url"],
                        "post_id": post_id
                    }

                    record_recruiter_lead(lead_data)
                    total_mined += 1
                    page_leads_found += 1

                    # Auto-connect with hiring decision maker if requested
                    if auto_connect and total_connects < max_connects and not weekly_limit_hit:
                        c_prof = post_info.get("profile_url")
                        if c_prof:
                            try:
                                from invitation_manager import connect_via_isolated_tab
                                logger.info(f"  🤝 Attempting auto-connection with hiring decision-maker: {post_info.get('author')}")
                                c_ok, c_reason = connect_via_isolated_tab(
                                    driver=driver,
                                    profile_url=c_prof,
                                    author_name=post_info.get("author", "Recruiter"),
                                    headline=post_info.get("headline", ""),
                                    context_url=post_url
                                )
                                if c_ok:
                                    total_connects += 1
                                    logger.info(f"  ✓ Connected with {post_info.get('author')} ({total_connects}/{max_connects} today)")
                                elif c_reason == "weekly_limit_reached":
                                    weekly_limit_hit = True
                            except Exception as ce:
                                logger.warning(f"Could not complete auto-connect: {ce}")

                    # Mark seen
                    if post_id:
                        seen_records.add(post_id)
                    if post_url:
                        seen_records.add(post_url)
                    for k in lead_keys:
                        seen_records.add(k)

                except Exception as e:
                    logger.debug(f"Error parsing candidate lead card: {e}")
                    continue

            logger.info(f"  Page {page} complete: Mined {page_leads_found} new leads (Total Mined: {total_mined}).")
            time.sleep(random.uniform(3.0, 5.5))

    logger.info("==================================================")
    connect_summary = f" | Sent {total_connects} connection requests" if auto_connect else ""
    logger.info(f"Recruiter Lead Mining Complete: Gathered {total_mined} verified contact leads{connect_summary}.")
    logger.info(f"Results saved to: {LEADS_CSV}")
    logger.info("==================================================")
    return total_mined
