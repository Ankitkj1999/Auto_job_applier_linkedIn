import os
import re
import csv
import time
import random
import logging
import subprocess
import urllib.parse
from datetime import datetime
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

logger = logging.getLogger("LinkedInBot")

TECH_COMMENTED_POSTS_CSV = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "tech_commented_posts.csv"
)

# 5 Core Pillars: Data/Lakehouse, DB Internals, Cloud Resilience, Security/CVEs, AI/LLM Systems
DEFAULT_TECH_QUERIES = [
    # 1. Data Engineering, PySpark, Lakehouse & Streaming
    '"PySpark" "optimization"',
    '"Databricks" "Lakehouse" "architecture"',
    '"Apache Iceberg" "Delta Lake"',
    '"Apache Spark" "performance tuning"',
    '"dbt" "data warehouse" "best practices"',
    '"Kafka" "streaming" "latency"',
    '"Airflow" "orchestration" "pipeline"',
    '"data modeling" "star schema" "scalability"',

    # 2. Database Systems & Internals
    '"PostgreSQL" "query optimization" "indexing"',
    '"PostgreSQL" "autovacuum" OR "index bloat"',
    '"Redis" "caching" "distributed lock"',
    '"database connection pool" "performance"',

    # 3. Cloud Infrastructure & Resiliency
    '"AWS" "outage" "post mortem"',
    '"GCP" "incident" "reliability"',
    '"cloud architecture" "multi-region" "failover"',
    '"DNS" "BGP" "infrastructure"',

    # 4. Cybersecurity & Vulnerabilities
    '"eMudhra" "certificate" OR "revocation"',
    '"vulnerability" "CVE" "exploit"',
    '"reverse engineering" "binary" OR "malware"',
    '"supply chain attack" "dependency"',

    # 5. Modern AI / LLM Systems
    '"RAG" "vector search" "hybrid search"',
    '"LLM latency" "embeddings" "evaluation"',
    '"agentic workflows" "LangChain" OR "LangGraph"',
]

# Patterns indicating hiring ads, job searches, referrals, or generic promotions to filter OUT
EXCLUDED_PATTERNS = [
    # Hiring announcements & recruitment
    r"\b(we are hiring|we['’]?re hiring|i am hiring|i['’]?m hiring|our team is hiring|my team is hiring)\b",
    r"\b(hiring for|now hiring|currently hiring|urgently hiring|actively hiring)\b",
    r"\b(we are looking for|we['’]?re looking for|looking for an? experienced|looking for a)\b",
    r"\b(openings?|job opening|vacanc(y|ies)|send resume|share (your )?cv|dm me|reach out at|apply at|apply here|apply link)\b",
    r"\b(job description|join our team|join my team|candidate(s)? profile|immediate joiner|notice period)\b",
    r"\b(work mode:\s*(100% remote|hybrid|on-site|remote)|duration:\s*\d+|experience:\s*\d+|exp:\s*\d+|yoe:\s*\d+)\b",
    r"\b(direct employee referral|employee referral|referral|referrals|referral drive)\b",
    r"\b(we have (an? )?opening|we have (a )?job opportunity|job opportunit(y|ies)|career opportunit(y|ies)|contract opportunit(y|ies)|contract role|hiring alert)\b",
    r"\b(send (your )?profile|share (your )?profile|email (your )?resume|share (your )?resume)\b",

    # Job seekers & personal milestones
    r"\b(open to work|looking for a job|looking for new opportunit|actively seeking)\b",
    r"\b(excited to share that i (joined|started)|thrilled to announce that i (joined|started))\b",
    r"\b(started a new position|earned the certificate|certificate of completion|badge)\b",

    # Promotional / sales / fluff
    r"\b(book a call|webinar|register now|use coupon|free masterclass|discount code)\b",
]

FORBIDDEN_COMMENT_OPENERS = [
    "great post",
    "insightful read",
    "insightful post",
    "very insightful",
    "thanks for sharing",
    "fascinating read",
    "couldn't agree more",
    "fascinating insights",
    "as an ai",
    "as a data engineer with",
    "in today's fast-paced",
    "kudos for sharing",
    "kudos to",
]


def parse_count_text(raw_text: str) -> int:
    """Parses social count string like '42', '1,234', '1.2K', '3M', '15 comments' into an integer."""
    if not raw_text:
        return 0
    clean = raw_text.strip().replace(",", "")
    # Handle '1.2K' -> 1200, '2M' -> 2000000
    m_k = re.search(r'([\d.]+)\s*k\b', clean, re.IGNORECASE)
    if m_k:
        try:
            return int(float(m_k.group(1)) * 1000)
        except Exception:
            return 0
    m_m = re.search(r'([\d.]+)\s*m\b', clean, re.IGNORECASE)
    if m_m:
        try:
            return int(float(m_m.group(1)) * 1000000)
        except Exception:
            return 0
    m_num = re.search(r'\d+', clean)
    if m_num:
        try:
            return int(m_num.group(0))
        except Exception:
            return 0
    return 0


def extract_engagement_metrics(container) -> tuple[int, int]:
    """
    Extracts (reactions_count, comments_count) from a LinkedIn post card.
    Returns (0, 0) if no social proof counts are visible or present.
    Strictly scopes to the post's social details bar (social-details-social-counts)
    to completely avoid author mutual connections or network proof.
    """
    reactions = 0
    comments = 0
    try:
        # Determine scopes: check container and any enclosing update wrapper
        scopes = [container]
        try:
            anc = container.find_elements(
                By.XPATH,
                "./ancestor::*[contains(@class, 'feed-shared-update-v2') or contains(@class, 'occludable-update') or contains(@class, 'reusable-search') or contains(@class, 'search-result')][1]"
            )
            if anc and anc[0] not in scopes:
                scopes.insert(0, anc[0])
        except Exception:
            pass

        for scope in scopes:
            # 1. Reactions: from reaction buttons, badges, and social counts
            if reactions == 0:
                r_elems = scope.find_elements(
                    By.XPATH,
                    ".//*[contains(@class, 'social-details-social-counts__reactions')] | "
                    ".//*[contains(@class, 'social-details-social-counts__count-value')] | "
                    ".//*[contains(@class, 'social-details-social-counts__reactions-count')] | "
                    ".//*[contains(@class, 'social-details-social-counts__social-proof-text')] | "
                    ".//li[contains(@class, 'social-details-social-counts__item--reactions')] | "
                    ".//span[contains(@class, 'reactions-count')] | "
                    ".//button[contains(@aria-label, 'Reaction button state:') or contains(@aria-label, 'reaction') or contains(@aria-label, 'reacted')]"
                )

                for el in r_elems:
                    aria = (el.get_attribute("aria-label") or "").strip()
                    txt = el.text.strip()

                    # A. Check text on reaction button/badge (e.g. "10", "1.2K", "Souaib ansari and 48 others")
                    if txt:
                        if "others" in txt.lower() and "and" in txt.lower():
                            m_oth = re.search(r'and\s+([\d,.]+\s*[km]?)\s+others', txt, re.IGNORECASE)
                            if m_oth:
                                reactions = max(reactions, parse_count_text(m_oth.group(1)) + 1)
                        else:
                            val = parse_count_text(txt)
                            if val > 0:
                                reactions = max(reactions, val)

                    # B. Check aria-label (e.g. "49 reactions", "1.2K reactions", "49 people reacted")
                    if aria:
                        m = re.search(r'([\d,.]+\s*[km]?)\s*(?:reaction|reacted|people|other)', aria, re.IGNORECASE)
                        if m:
                            reactions = max(reactions, parse_count_text(m.group(1)))

            # 2. Comments: from comment buttons, badges, and social counts
            if comments == 0:
                c_elems = scope.find_elements(
                    By.XPATH,
                    ".//*[contains(@class, 'social-details-social-counts__comments')] | "
                    ".//li[contains(@class, 'social-details-social-counts__item--comments')] | "
                    ".//*[contains(@class, 'comments-count')] | "
                    ".//button[contains(@aria-label, 'Comment') or contains(@aria-label, 'comment')]"
                )

                for el in c_elems:
                    aria = (el.get_attribute("aria-label") or "").strip()
                    txt = el.text.strip()

                    # Modern 2026 search cards: <button aria-label="Comment">7</button>
                    if txt:
                        val = parse_count_text(txt)
                        if val > 0:
                            comments = max(comments, val)

                    # Check aria-label (e.g. "7 comments")
                    if aria and comments == 0:
                        m = re.search(r'([\d,.]+\s*[km]?)\s*comment', aria, re.IGNORECASE)
                        if m:
                            comments = max(comments, parse_count_text(m.group(1)))

            if reactions > 0 or comments > 0:
                break
    except Exception:
        pass

    return reactions, comments


def passes_engagement_thresholds(
    reactions: int,
    comments: int,
    min_reactions: int = 5,
    max_reactions: int = 1000,
    min_comments: int = 0,
    max_comments_on_post: int = 80
) -> tuple[bool, str]:
    """
    Validates that a post meets the 'Sweet Spot' of LinkedIn engagement:
    Popular enough for real people and recruiters to see your comment,
    but not so saturated that your comment gets lost in the noise.
    """
    has_baseline = (reactions >= min_reactions)
    if min_comments > 0 and comments >= min_comments:
        has_baseline = True

    if not has_baseline:
        return False, f"Low engagement (reactions: {reactions}/{min_reactions}, comments: {comments}/{min_comments})"

    if max_reactions and reactions > max_reactions:
        return False, f"Over-saturated post (reactions: {reactions} > {max_reactions}, comment risk of getting buried)"

    if max_comments_on_post and comments > max_comments_on_post:
        return False, f"Over-saturated comments (comments: {comments} > {max_comments_on_post}, discussion already crowded)"

    return True, f"Engaging post (reactions: {reactions}, comments: {comments})"


def init_tech_commented_posts_csv():
    """Initializes tech_commented_posts.csv if it does not already exist, and migrates headers if needed."""
    if not os.path.isfile(TECH_COMMENTED_POSTS_CSV):
        with open(TECH_COMMENTED_POSTS_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Date",
                "Post ID / URN",
                "Author",
                "Author Headline",
                "Search Query",
                "Reactions",
                "Comments Count",
                "Snippet Preview",
                "Generated Comment",
                "Status",
                "Post URL"
            ])
        return

    # Check if migration is needed for existing CSV
    try:
        with open(TECH_COMMENTED_POSTS_CSV, "r", encoding="utf-8") as f:
            first_line = f.readline()
        if "Reactions" not in first_line:
            with open(TECH_COMMENTED_POSTS_CSV, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                rows = list(reader)
            if rows:
                new_header = [
                    "Date", "Post ID / URN", "Author", "Author Headline", "Search Query",
                    "Reactions", "Comments Count", "Snippet Preview", "Generated Comment", "Status", "Post URL"
                ]
                new_rows = [new_header]
                for row in rows[1:]:
                    if len(row) == 9:
                        new_row = row[:5] + ["0", "0"] + row[5:]
                        new_rows.append(new_row)
                    else:
                        new_rows.append(row)
                with open(TECH_COMMENTED_POSTS_CSV, "w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerows(new_rows)
    except Exception as e:
        logger.warning(f"Could not migrate tech_commented_posts.csv headers: {e}")


def load_previously_commented_ids() -> set:
    """Loads all post IDs/URNs that were already commented on or previewed."""
    init_tech_commented_posts_csv()
    commented_ids = set()
    try:
        with open(TECH_COMMENTED_POSTS_CSV, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                pid = (row.get("Post ID / URN") or "").strip()
                if pid:
                    commented_ids.add(pid)
    except Exception as e:
        logger.warning(f"Could not load tech commented posts CSV: {e}")
    return commented_ids


def record_tech_comment(
    post_id: str,
    author: str,
    headline: str,
    query: str,
    snippet: str,
    comment: str,
    status: str,
    url: str,
    reactions: int = 0,
    comments_count: int = 0
):
    """Appends an interaction record to tech_commented_posts.csv."""
    init_tech_commented_posts_csv()
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(TECH_COMMENTED_POSTS_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                now_str,
                post_id,
                author,
                headline,
                query,
                reactions,
                comments_count,
                snippet[:120].replace("\n", " "),
                comment,
                status,
                url
            ])
    except Exception as e:
        logger.warning(f"Could not write to tech commented posts CSV: {e}")


def is_suitable_technical_post(snippet: str) -> tuple[bool, str]:
    """
    Evaluates whether a post is a substantive technical/architectural post
    worth engaging with, filtering out job ads, referrals, personal certificates, non-English posts, and fluff.
    """
    if not snippet or len(snippet.strip()) < 100:
        return False, "Snippet too brief or empty (<100 characters)"

    # Filter out predominantly non-Latin scripts (Arabic, Cyrillic, Chinese, Devanagari, etc.)
    non_latin_count = sum(
        1 for ch in snippet
        if any(
            start <= ord(ch) <= end
            for start, end in [
                (0x0600, 0x06FF),  # Arabic
                (0x0400, 0x04FF),  # Cyrillic
                (0x0900, 0x097F),  # Devanagari
                (0x4E00, 0x9FFF),  # CJK
                (0x3040, 0x30FF),  # Japanese
                (0xAC00, 0xD7AF),  # Korean
            ]
        )
    )
    if non_latin_count > 10:
        return False, "Non-English / non-Latin script detected"

    # Normalize unicode curly quotes and casing
    s_clean = snippet.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')

    # Exclude common foreign romance phrases when whole post is non-English
    romance_markers = [
        " oportunidade ", " vagas ", " desenvolvedor ", " para quem ", " não perca ",
        " corregir un dato ", " información de un ", " qué pasó con "
    ]
    s_spaced = f" {s_clean} "
    for marker in romance_markers:
        if marker in s_spaced:
            return False, "Non-English content detected"

    for pattern in EXCLUDED_PATTERNS:
        if re.search(pattern, s_clean, re.IGNORECASE):
            return False, f"Matches excluded non-technical/hiring pattern: {pattern}"

    return True, "Substantive technical post"


def generate_tech_comment(
    author: str,
    headline: str,
    snippet: str,
    topic: str,
    personals: dict = None,
    skills_exp: dict = None,
) -> str:
    """
    Generates an authentic, relatable comment grounded in the configured user persona
    (role, experience, and skills) using Antigravity's LLM engine.
    Uses simple, clear English without corporate jargon, buzzwords, or lecturing.
    """
    personals = personals or {}
    skills_exp = skills_exp or {}
    persona_name = str(personals.get("full_name") or "").strip()
    persona_role = str(personals.get("current_designation") or "Software & Data Engineer").strip()
    persona_city = str(personals.get("current_city") or "").strip()
    persona_country = str(personals.get("current_country") or "").strip()
    loc_parts = [p for p in (persona_city, persona_country) if p]
    loc_phrase = f" based in {', '.join(loc_parts)}" if loc_parts else ""
    exp_years = personals.get("total_experience_years", 3)
    top_skills = ", ".join(list(skills_exp.keys())[:5]) if skills_exp else "Python, SQL, and Cloud infrastructure"
    identity_prefix = f"You are {persona_name}, a " if persona_name else "You are a "

    prompt = f"""{identity_prefix}{persona_role}{loc_phrase} with around {exp_years} years of hands-on experience in {top_skills}. Write in simple, clear, everyday English sentences.

Write a very short LinkedIn comment (10-25 words, 1-2 simple sentences) on this technical post:
---
Author: {author} ({headline})
Topic: {topic}
Post Content:
{snippet[:1000]}
---

Guidelines:
1. Persona: Early-career practitioner (~3 years experience). Humble, curious, and practical. Do NOT lecture, patronize, give unsolicited advice, or pretend to be a senior architect.
2. Voice & Tone: Simple everyday English. Clear, modest, and conversational. Avoid fancy vocabulary (no 'testament', 'intricacies', 'paramount', 'delve', 'imperative') and avoid Silicon Valley idioms (no 'pipeline firefighting', 'dialling in', 'shines for bursty', 'data gravity', 'thrashing').
3. Comment Angle (pick the most natural one):
   - A curious, genuine question asking how they solved a specific practical detail (e.g. latency, cost, scaling, failover, or tooling).
   - OR a brief relatable observation from daily engineering work (e.g. table partitioning, autovacuum tuning, or shuffle issues).
   - OR if it is a certification / course completion milestone: warm, polite congratulations with a simple mention of a concept you found useful or want to learn.
4. Length: Very short (10 to 25 words max). 1 or at most 2 simple sentences.
5. STRICT NEGATIVE CONSTRAINTS:
   - NEVER start with 'Great post', 'Insightful read', 'Thanks for sharing', or generic praise.
   - NEVER sound preachy, arrogant, or speak like a 15-year veteran architect.
   - NO hashtags, NO bullet points, NO emojis (or max 1 simple emoji if natural).
   - NEVER speak in the third person or say 'As an AI' or 'As a data engineer with X years'.
6. Return ONLY the comment text."""

    try:
        # Run prompt through Antigravity CLI non-interactively with fast low effort
        result = subprocess.run(
            ["agy", "--effort", "low", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=35
        )
        if result.returncode == 0 and result.stdout.strip():
            comment = result.stdout.strip()
            # Clean up outer quotes
            if (comment.startswith('"') and comment.endswith('"')) or (comment.startswith("'") and comment.endswith("'")):
                comment = comment[1:-1].strip()

            # Sanitize forbidden openers
            c_low = comment.lower()
            for opener in FORBIDDEN_COMMENT_OPENERS:
                if c_low.startswith(opener):
                    parts = comment.split(",", 1)
                    if len(parts) > 1 and len(parts[1].strip()) > 10:
                        comment = parts[1].strip()
                        comment = comment[0].upper() + comment[1:]
                    break

            word_count = len(comment.split())
            if 6 <= word_count <= 35:
                return comment
            logger.debug(f"Comment word count out of range ({word_count} words): {comment}")
    except Exception as e:
        logger.warning(f"Error calling Antigravity LLM engine for comment generation: {e}")

    return ""


def build_tech_search_url(
    query: str,
    freshness: str = "past-week",
    page: int = 1,
    sort_by: str = "relevance"
) -> str:
    """
    Builds the LinkedIn content search URL for technical posts.
    sort_by: 'relevance' (LinkedIn Top Match, default) or 'date_posted' (Strictly newest first)
    """
    base = "https://www.linkedin.com/search/results/content/?"
    params = {
        "keywords": query,
        "origin": "GLOBAL_SEARCH_HEADER",
    }
    # LinkedIn defaults to Top Match (Relevance) when sortBy is omitted.
    # We only set sortBy="date_posted" if explicitly requested.
    if sort_by == "date_posted":
        params["sortBy"] = '"date_posted"'

    if freshness in ("past-24h", "past-week", "past-month"):
        params["datePosted"] = f'"{freshness}"'
    if page > 1:
        params["page"] = str(page)

    return base + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def extract_tech_posts(driver: WebDriver) -> list:
    """
    Extracts post cards with author, headline, snippet, URN, engagement metrics,
    and comment controls, sorted descending by engagement score.
    """
    items = []

    # 1. Primary: match post cards across LinkedIn content search (modern 2026 FeedType and classic fie-impression-container)
    raw_cards = driver.find_elements(
        By.XPATH,
        "//div[starts-with(@id, 'expanded') and contains(@id, 'FeedType')] | "
        "//div[contains(@class, 'fie-impression-container') or contains(@class, 'feed-shared-update-v2') or contains(@data-urn, 'urn:li:activity')]"
    )
    modern_cards = []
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
        if enclosing not in modern_cards:
            modern_cards.append(enclosing)

    # 2. Fallback: locate via Comment action buttons climbing to their post container
    if not modern_cards:
        c_btns = driver.find_elements(
            By.XPATH,
            "//button[contains(@aria-label, 'Comment on') or normalize-space(@aria-label)='Comment' or contains(@class, 'comment-button')]"
        )
        for btn in c_btns:
            try:
                p_card = btn.find_element(
                    By.XPATH,
                    "./ancestor::*[contains(@class, 'reusable-search__result-container') or contains(@class, 'entity-result') or contains(@class, 'fie-impression-container') or contains(@class, 'feed-shared-update-v2') or .//button[contains(@aria-label, 'Open control menu for post by')] or .//*[@data-testid='expandable-text-box']][1]"
                )
                if p_card and p_card not in modern_cards:
                    modern_cards.append(p_card)
            except Exception:
                pass

    # 3. Fallback: locate via Reaction buttons (Strategy 1 from post_engager.py)
    if not modern_cards:
        rx_btns = driver.find_elements(
            By.XPATH,
            "//button[contains(@aria-label, 'Reaction button state:') or contains(@aria-label, 'reaction') or .//svg[@id='thumbs-up-outline-small' or @id='thumbs-up-small']]"
        )
        for btn in rx_btns:
            try:
                p_card = btn.find_element(
                    By.XPATH,
                    "./ancestor::*[contains(@class, 'reusable-search__result-container') or contains(@class, 'entity-result') or contains(@class, 'fie-impression-container') or contains(@class, 'feed-shared-update-v2') or .//button[contains(@aria-label, 'Open control menu for post by')] or .//*[@data-testid='expandable-text-box']][1]"
                )
                if p_card and p_card not in modern_cards:
                    modern_cards.append(p_card)
            except Exception:
                pass

    for card in modern_cards:
        try:
            if not card.is_displayed():
                continue

            author = "Unknown"
            headline = ""
            snippet = ""
            post_id = ""
            post_url = ""

            # Post ID / URN
            post_id = card.get_attribute("data-urn") or ""
            if not post_id:
                try:
                    links = card.find_elements(By.XPATH, ".//a[contains(@href, '/feed/update/') or contains(@href, '/posts/')]")
                    if links:
                        post_url = links[0].get_attribute("href") or ""
                        m_urn = re.search(r'(urn:li:[^/?]+)', post_url)
                        if m_urn:
                            post_id = m_urn.group(1)
                except Exception:
                    pass

            # Author & Headline
            try:
                name_elem = card.find_element(
                    By.XPATH,
                    ".//span[contains(@class, 'update-components-actor__name')] | .//span[contains(@class, 'feed-shared-actor__name')] | .//button[contains(@aria-label, 'Open control menu for post by')]"
                )
                lbl = name_elem.get_attribute("aria-label") or ""
                if "post by" in lbl.lower():
                    m = re.search(r'post by (.*)', lbl, re.IGNORECASE)
                    if m:
                        author = m.group(1).strip()
                if author == "Unknown":
                    author = name_elem.text.strip().split("\n")[0]
            except Exception:
                pass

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

            # Snippet
            try:
                text_elem = card.find_element(
                    By.XPATH,
                    ".//*[@data-testid='expandable-text-box'] | .//div[contains(@class, 'feed-shared-text')] | .//span[contains(@class, 'break-words')]"
                )
                snippet = re.sub(r'\s+', ' ', text_elem.text).strip()
            except Exception:
                pass

            if not post_id and snippet:
                post_id = f"{author}_{re.sub(r'[^a-zA-Z0-9]', '', snippet[:30])}"

            if not post_url and "urn:li:" in post_id:
                post_url = f"https://www.linkedin.com/feed/update/{post_id}/"

            # Engagement proof: reactions count and comments count
            reactions, comments_count = extract_engagement_metrics(card)
            # Weighted popularity score: reactions + 2x comments (comments indicate active discussions)
            engagement_score = float(reactions + (comments_count * 2))

            items.append({
                "container": card,
                "author": author,
                "author_headline": headline,
                "snippet": snippet,
                "post_id": post_id,
                "url": post_url,
                "reactions": reactions,
                "comments_count": comments_count,
                "engagement_score": engagement_score,
            })
        except Exception:
            continue

    # Deduplicate within batch by both post_id and author+snippet
    seen = set()
    deduped = []
    for item in items:
        p_id = item["post_id"]
        c_key = f"{item['author']}_{item['snippet'][:40]}"
        if p_id and p_id in seen:
            continue
        if c_key in seen:
            continue
        if p_id:
            seen.add(p_id)
        seen.add(c_key)
        deduped.append(item)

    # Sort descending by engagement score so highest visibility posts are analyzed first
    deduped.sort(key=lambda x: x["engagement_score"], reverse=True)
    return deduped


def execute_comment(
    driver: WebDriver,
    container,
    comment_text: str,
    preview: bool = True
) -> tuple[bool, str]:
    """
    Submits a comment on LinkedIn using human-like typing simulation.
    If preview=True, skips DOM submission and safely reports PREVIEW.
    """
    if preview:
        return True, "PREVIEW"

    try:
        # 1. Scroll post container into view first
        driver.execute_script("arguments[0].scrollIntoView({behavior: 'instant', block: 'center'});", container)
        time.sleep(0.4)

        # 2. Locate Comment action button (avoiding social count buttons like '15 comments')
        comment_btn = None
        for sel in [
            ".//button[contains(@aria-label, 'Comment on')]",
            ".//button[normalize-space(@aria-label)='Comment']",
            ".//button[.//span[normalize-space()='Comment'] and not(contains(@aria-label, 'reaction')) and not(contains(@aria-label, 'comment count'))]",
            ".//button[contains(@class, 'comment-button')]",
            ".//button[.//svg[@id='comment-small' or @id='comment-outline-small']]"
        ]:
            b_elems = container.find_elements(By.XPATH, sel)
            for b in b_elems:
                p_cls = b.get_attribute("class") or ""
                b_aria = (b.get_attribute("aria-label") or "").lower()
                # Exclude reaction or comment count buttons in social proof bar
                if "social-details" in p_cls or "reactions-count" in p_cls or "comments-count" in p_cls:
                    continue
                if re.search(r'\d+\s+comment', b_aria):
                    continue
                if b.is_displayed():
                    comment_btn = b
                    break
            if comment_btn:
                break

        # Fallback: check ancestor or parent of container if container was slightly inner
        if not comment_btn:
            try:
                for ancestor_xpath in [
                    "./ancestor::div[contains(@class, 'fie-impression-container') or contains(@class, 'feed-shared-update-v2') or contains(@data-urn, 'urn:li:activity')][1]",
                    ".."
                ]:
                    ancestor_post = container.find_element(By.XPATH, ancestor_xpath)
                    for sel in [
                        ".//button[contains(@aria-label, 'Comment on')]",
                        ".//button[normalize-space(@aria-label)='Comment']",
                        ".//button[contains(@class, 'comment-button')]"
                    ]:
                        b_elems = ancestor_post.find_elements(By.XPATH, sel)
                        for b in b_elems:
                            if b.is_displayed():
                                comment_btn = b
                                container = ancestor_post
                                break
                        if comment_btn:
                            break
                    if comment_btn:
                        break
            except Exception:
                pass

        if not comment_btn:
            logger.warning("Could not locate Comment button on post card.")
            return False, "NO_COMMENT_BUTTON"

        # Check if comments are disabled on the post
        is_disabled = comment_btn.get_attribute("disabled") or (comment_btn.get_attribute("aria-disabled") == "true")
        if is_disabled:
            logger.warning("Comments are disabled on this post.")
            return False, "COMMENTS_DISABLED"

        # 3. Scroll Comment button directly into center of viewport so it's not obscured by global nav or sticky bars
        driver.execute_script("arguments[0].scrollIntoView({behavior: 'instant', block: 'center'});", comment_btn)
        time.sleep(0.4)

        # 4. Click Comment button to open comment input box
        clicked = False
        try:
            comment_btn.click()
            clicked = True
        except Exception:
            pass

        if not clicked:
            try:
                driver.execute_script("""
                    var el = arguments[0];
                    var opts = {bubbles: true, cancelable: true, view: window};
                    el.dispatchEvent(new MouseEvent('mousedown', opts));
                    el.dispatchEvent(new MouseEvent('mouseup', opts));
                    el.dispatchEvent(new MouseEvent('click', opts));
                """, comment_btn)
                clicked = True
            except Exception as e:
                logger.debug(f"JS click failed: {e}")

        # 5. Poll for editor up to 7.0 seconds (handling network delay for comments mount)
        editor = None
        start_t = time.time()
        while time.time() - start_t < 7.0:
            # Check for dummy placeholder or unexpanded editor and click to activate
            for pl_sel in [
                ".//button[contains(@class, 'comments-comment-box__placeholder')]",
                ".//div[contains(@class, 'comments-comment-box__dummy-editor')]",
                ".//div[contains(@class, 'comments-comment-box')]//div[contains(@class, 'editor-content') and not(@contenteditable='true')]"
            ]:
                pl_elems = container.find_elements(By.XPATH, pl_sel)
                if not pl_elems:
                    try:
                        pl_elems = container.find_element(By.XPATH, "..").find_elements(By.XPATH, pl_sel)
                    except Exception:
                        pass
                if pl_elems and pl_elems[0].is_displayed():
                    try:
                        pl_elems[0].click()
                    except Exception:
                        driver.execute_script("arguments[0].click();", pl_elems[0])
                    time.sleep(0.4)
                    break

            for ed_sel in [
                ".//div[contains(@class, 'ql-editor') and @contenteditable='true']",
                ".//div[@contenteditable='true' and contains(@role, 'textbox')]",
                ".//div[contains(@class, 'comments-comment-box__editor')]//*[@contenteditable='true']",
                ".//div[contains(@class, 'comments-comment-box')]//*[@contenteditable='true']",
                ".//div[@contenteditable='true']"
            ]:
                # A: Inside container
                ed_elems = container.find_elements(By.XPATH, ed_sel)
                # B: Inside parent of container
                if not ed_elems:
                    try:
                        ed_elems = container.find_element(By.XPATH, "..").find_elements(By.XPATH, ed_sel)
                    except Exception:
                        pass
                # C: In comment_btn's following sibling
                if not ed_elems and comment_btn:
                    try:
                        p_box = comment_btn.find_element(By.XPATH, "./following::div[contains(@class, 'comments-comment-box')][1]")
                        ed_elems = p_box.find_elements(By.XPATH, ed_sel)
                    except Exception:
                        pass
                # D: In global newly visible comment-box editor
                if not ed_elems:
                    try:
                        all_ed = driver.find_elements(By.XPATH, f"//div[contains(@class, 'comments-comment-box')]//{ed_sel.lstrip('.//')}")
                        ed_elems = [e for e in all_ed if e.is_displayed()]
                    except Exception:
                        pass

                for ed in ed_elems:
                    try:
                        driver.execute_script("arguments[0].scrollIntoView({behavior: 'instant', block: 'center'});", ed)
                    except Exception:
                        pass
                    if ed.is_displayed():
                        editor = ed
                        break
                if editor:
                    break
            if editor:
                break
            time.sleep(0.4)

        if not editor:
            logger.warning("Could not locate comment text editor after clicking Comment button.")
            return False, "NO_EDITOR"

        # 6. Type humanly into the comment editor
        try:
            editor.click()
        except Exception:
            driver.execute_script("arguments[0].focus();", editor)
        time.sleep(0.3)

        for ch in comment_text:
            editor.send_keys(ch)
            time.sleep(random.uniform(0.015, 0.045))

        # Fallback if text not entered via send_keys
        time.sleep(0.5)
        if not editor.text.strip():
            driver.execute_script("""
                arguments[0].focus();
                arguments[0].innerText = arguments[1];
                arguments[0].dispatchEvent(new Event('input', {bubbles: true}));
            """, editor, comment_text)

        time.sleep(random.uniform(1.2, 1.8))

        # 7. Locate Submit button
        submit_btn = None
        # Try inside editor's enclosing form first
        try:
            form = editor.find_element(By.XPATH, "./ancestor::form[1]")
            for sub_sel in [
                ".//button[contains(@class, 'comments-comment-box__submit-button')]",
                ".//button[normalize-space()='Post' or normalize-space()='Comment']",
                ".//button[contains(@class, 'artdeco-button--primary') and .//span[normalize-space()='Post' or normalize-space()='Comment']]"
            ]:
                s_elems = form.find_elements(By.XPATH, sub_sel)
                for s in s_elems:
                    if s.is_displayed() and s.is_enabled():
                        submit_btn = s
                        break
                if submit_btn:
                    break
        except Exception:
            pass

        # Fallback search from container, parent, or document
        if not submit_btn:
            for sub_sel in [
                ".//button[contains(@class, 'comments-comment-box__submit-button')]",
                ".//button[normalize-space()='Post' or normalize-space()='Comment']",
                ".//button[contains(@class, 'artdeco-button--primary') and .//span[normalize-space()='Post' or normalize-space()='Comment']]"
            ]:
                s_elems = container.find_elements(By.XPATH, sub_sel)
                if not s_elems:
                    try:
                        s_elems = container.find_element(By.XPATH, "..").find_elements(By.XPATH, sub_sel)
                    except Exception:
                        pass
                if not s_elems:
                    try:
                        all_sub = driver.find_elements(By.XPATH, f"//div[contains(@class, 'comments-comment-box')]//{sub_sel.lstrip('.//')}")
                        s_elems = [s for s in all_sub if s.is_displayed() and s.is_enabled()]
                    except Exception:
                        pass
                for s in s_elems:
                    if s.is_displayed() and s.is_enabled():
                        submit_btn = s
                        break
                if submit_btn:
                    break

        if not submit_btn:
            logger.warning("Could not locate active Submit button for comment.")
            return False, "NO_SUBMIT_BUTTON"

        # Scroll submit button into view
        driver.execute_script("arguments[0].scrollIntoView({behavior: 'instant', block: 'center'});", submit_btn)
        time.sleep(0.3)

        # Click submit
        try:
            submit_btn.click()
        except Exception:
            driver.execute_script("""
                var el = arguments[0];
                var opts = {bubbles: true, cancelable: true, view: window};
                el.dispatchEvent(new MouseEvent('mousedown', opts));
                el.dispatchEvent(new MouseEvent('mouseup', opts));
                el.dispatchEvent(new MouseEvent('click', opts));
            """, submit_btn)

        time.sleep(2.0)
        return True, "POSTED"
    except Exception as e:
        logger.warning(f"Exception during comment submission: {e}")
        return False, f"ERROR: {e}"


def engage_with_tech_posts(
    driver: WebDriver,
    config: dict,
    max_comments_override: int = None,
    preview_override: bool = None,
    min_reactions_override: int = None,
    sort_by_override: str = None
) -> int:
    """
    Finds high-signal, popular technical posts (Lakehouse, DB internals, Cloud Resiliency, Security, AI),
    generates quiet-competence observations via Antigravity LLM, and comments or previews them.
    """
    from browser import safe_get
    from profile_visitor import recycle_browser_tab, recover_crashed_tab
    from post_engager import dynamic_scroll_page, check_for_linkedin_restrictions

    tech_cfg = config.get("tech_engagement", {})
    queries = tech_cfg.get("search_queries", DEFAULT_TECH_QUERIES)

    # Preview mode defaults to TRUE for absolute safety
    preview = preview_override if preview_override is not None else tech_cfg.get("preview_mode", True)

    raw_max = max_comments_override if max_comments_override is not None else tech_cfg.get("max_comments_per_run", 3)
    max_comments = min(raw_max or 3, 5)  # Hard safety cap of 5 comments max

    freshness = tech_cfg.get("freshness", "past-week")
    sort_by = sort_by_override or tech_cfg.get("sort_by", "relevance")
    min_reactions = min_reactions_override if min_reactions_override is not None else tech_cfg.get("min_reactions", 5)
    max_reactions = tech_cfg.get("max_reactions", 1000)
    min_comments = tech_cfg.get("min_comments", 2)
    max_comments_on_post = tech_cfg.get("max_comments_on_post", 80)

    previously_commented = load_previously_commented_ids()

    total_processed = 0

    mode_label = "PREVIEW / DRY-RUN (No comments will be posted)" if preview else "LIVE POSTING"
    logger.info("==================================================")
    logger.info(f"   STARTING TECH POST ENGAGEMENT [{mode_label}]")
    logger.info(f"   Target: {max_comments} High-Signal Comments | Freshness: {freshness} | Sort: {sort_by}")
    logger.info(f"   Popularity Filter: Min {min_reactions} Reactions (or {min_comments} Comments) | Max {max_reactions} Reactions")
    logger.info("   Pillars: Data Platforms, DB Internals, Cloud Outages, Security, AI")
    logger.info("==================================================")

    # Shuffle queries to ensure natural topic distribution across runs
    shuffled_queries = list(queries)
    random.shuffle(shuffled_queries)

    for q_idx, query in enumerate(shuffled_queries, 1):
        if total_processed >= max_comments:
            break

        query_engaged = False
        for page_num in (1, 2):
            if total_processed >= max_comments or query_engaged:
                break

            logger.info(f"\n[{q_idx}/{len(shuffled_queries)}] Searching Tech Posts: {query} (Page {page_num}, {freshness}, sort={sort_by})")
            search_url = build_tech_search_url(query, freshness=freshness, page=page_num, sort_by=sort_by)
            loaded = safe_get(driver, search_url, timeout=35)
            if not loaded:
                recover_crashed_tab(driver)
                safe_get(driver, search_url, timeout=35)

            if check_for_linkedin_restrictions(driver):
                logger.warning("Terminating run early to protect your LinkedIn account.")
                return total_processed

            time.sleep(random.uniform(2.5, 3.5))

            # Gentle scroll to render feed posts
            for _ in range(2):
                dynamic_scroll_page(driver, direction="down", amount=750)
                time.sleep(random.uniform(0.6, 1.0))

            posts = extract_tech_posts(driver)
            logger.info(f"Found {len(posts)} technical post cards on page {page_num}.")
            if not posts:
                break

            for post_idx, post_item in enumerate(posts, 1):
                if total_processed >= max_comments or query_engaged:
                    break

                post_id = post_item["post_id"]
                author = post_item["author"]
                headline = post_item["author_headline"]
                snippet = post_item["snippet"]
                url = post_item["url"]
                reactions = post_item["reactions"]
                comments_count = post_item["comments_count"]
                eng_score = post_item["engagement_score"]

                if post_id in previously_commented:
                    logger.info(f"  [Skip] {author}: Already engaged or previewed in past run")
                    continue

                # Engagement & Popularity Filter
                eng_ok, eng_reason = passes_engagement_thresholds(
                    reactions=reactions,
                    comments=comments_count,
                    min_reactions=min_reactions,
                    max_reactions=max_reactions,
                    min_comments=min_comments,
                    max_comments_on_post=max_comments_on_post
                )
                if not eng_ok:
                    logger.info(f"  [Skip] {author}: {eng_reason}")
                    continue

                suitable, reason = is_suitable_technical_post(snippet)
                if not suitable:
                    logger.debug(f"  [Skip] {author}: {reason}")
                    continue

                logger.info(f"  Analyzing Tech Post by {author} ({headline or 'Author'}) | {reactions} reactions, {comments_count} comments (Score: {eng_score:.0f})...")
                comment = generate_tech_comment(
                    author,
                    headline,
                    snippet,
                    query,
                    personals=config.get("personals", {}),
                    skills_exp=config.get("skills_experience", {}),
                )
                if not comment:
                    logger.info("  [Skip] LLM could not generate a high-signal comment.")
                    continue

                # Output formatted preview card to console
                print("\n" + "-" * 60)
                print(f"📌 AUTHOR:      {author} ({headline or 'Engineer'})")
                print(f"🏷️ TOPIC:       {query}")
                print(f"🔥 ENGAGEMENT:  {reactions} reactions | {comments_count} comments (Score: {eng_score:.0f})")
                print(f"📝 SNIPPET:     {snippet[:160]}...")
                print(f"💡 COMMENT:     \"{comment}\"")
                print(f"🔗 URL:         {url or 'In feed'}")
                print(f"🛡️ MODE:        {mode_label}")
                print("-" * 60 + "\n")

                # If element reference became stale (e.g. after prior post DOM expansion), re-acquire container
                post_container = post_item["container"]
                try:
                    _ = post_container.is_displayed()
                except Exception:
                    if "urn:li:" in post_id:
                        c_elems = driver.find_elements(By.XPATH, f"//div[@data-urn='{post_id}' or contains(@data-urn, '{post_id}')]")
                        if c_elems:
                            post_container = c_elems[0]

                success, status = execute_comment(
                    driver,
                    post_container,
                    comment,
                    preview=preview
                )

                if success:
                    total_processed += 1
                    query_engaged = True
                    previously_commented.add(post_id)
                    record_tech_comment(
                        post_id, author, headline, query, snippet, comment, status, url,
                        reactions=reactions, comments_count=comments_count
                    )

                    # Save author to CRM as TECH_PEER
                    if url:
                        try:
                            from crm_db import upsert_person, record_interaction, extract_clean_slug
                            author_slug = extract_clean_slug(url)
                            if author_slug and author_slug not in {"me", "unavailable"}:
                                upsert_person(
                                    slug=author_slug,
                                    name=author,
                                    headline=headline,
                                    profile_url=url,
                                    relationship_status="TECH_PEER",
                                    notes=f"Discovered via technical topic: {query[:50]} ({reactions} likes, {comments_count} comments)"
                                )
                                record_interaction(
                                    slug=author_slug,
                                    interaction_type="COMMENT_POST" if not preview else "PREVIEW_COMMENT",
                                    context_url=url,
                                    details=f"Generated comment: {comment[:80]}"
                                )
                        except Exception:
                            pass

                    if not preview:
                        rest_time = random.uniform(15.0, 28.0)
                        logger.info(f"Comment posted! Resting {rest_time:.1f}s before next interaction...")
                        time.sleep(rest_time)
                    else:
                        time.sleep(0.5)

                    break

    logger.info("==================================================")
    logger.info(f"Tech Post Engagement Complete: Processed {total_processed}/{max_comments} posts.")
    logger.info(f"Logged history to: {TECH_COMMENTED_POSTS_CSV}")
    logger.info("==================================================")
    return total_processed


def run_standalone_test():
    """Runs a simulated technical post comment generation test without needing a browser."""
    print("=" * 60)
    print("      RUNNING TECH COMMENT GENERATOR SIMULATION TEST")
    print("=" * 60)

    sample_posts = [
        {
            "author": "Marcus Vance",
            "headline": "Staff Distributed Systems Engineer @ Stripe",
            "topic": '"GCP" "incident" "reliability"',
            "snippet": "Yesterday's packet loss in us-central1 was triggered by a control plane regression during a progressive rollout of SDN flow table optimizations. While multi-region traffic shifted gracefully, internal cross-region replication queues swelled to 10M events before alarms tripped."
        },
        {
            "author": "Dr. Elena Rostova",
            "headline": "Principal Database Architect",
            "topic": '"PostgreSQL" "indexing" "performance"',
            "snippet": "A subtle pitfall in PostgreSQL: B-tree indexes on UUID columns lead to random page writes and massive cache churn under high-concurrency ingestion. Switching to sequential UUIDv7 reduced buffer cache misses by 64% and prevented autovacuum starvation."
        },
        {
            "author": "Rohit Verma",
            "headline": "Head of Data Engineering @ FinTech Corp",
            "topic": '"Apache Iceberg" "Delta Lake"',
            "snippet": "We migrated our multi-terabyte financial transactions data lake from raw Parquet to Apache Iceberg on AWS S3. Hidden partitioning and copy-on-write snapshotting completely eliminated small-file accumulation and cut query planning time from 40s to 1.8s."
        },
        {
            "author": "Sarah Lin",
            "headline": "Security Researcher & AppSec Lead",
            "topic": '"eMudhra" "certificate" OR "revocation"',
            "snippet": "The recent eMudhra certificate authority issue underscores how brittle enterprise PKI still is. When root trust or intermediate CRL distribution points fail, hard-failing clients drop connections while soft-failing ones create massive silent vulnerabilities."
        }
    ]

    for idx, sample in enumerate(sample_posts, 1):
        print(f"\n[{idx}/4] Testing Topic: {sample['topic']}")
        print(f"Author: {sample['author']} ({sample['headline']})")
        print(f"Snippet: {sample['snippet']}")
        comment = generate_tech_comment(
            sample["author"],
            sample["headline"],
            sample["snippet"],
            sample["topic"]
        )
        print(f"Generated Comment:\n  \"{comment}\"")
        assert len(comment) > 0, "Failed to generate comment!"
        print("✓ Verified!")

    print("\n" + "=" * 60)
    print("ALL SIMULATION TESTS PASSED SUCCESSFULLY!")
    print("=" * 60)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="LinkedIn Tech Post Engagement & Quiet-Competence Commenter")
    parser.add_argument("--test-generator", action="store_true", help="Run simulated generation test on sample posts")
    parser.add_argument("--preview", action="store_true", default=True, help="Preview generated comments without posting")
    parser.add_argument("--live", action="store_true", help="Actually post comments live to LinkedIn")
    parser.add_argument("--max-comments", type=int, default=3, help="Max comments to process (default: 3, max: 5)")
    parser.add_argument("--sort-by", choices=["relevance", "date_posted"], default=None, help="Sort posts by relevance (top match) or date_posted")
    parser.add_argument("--min-reactions", type=int, default=None, help="Minimum reactions threshold (default: 5)")
    args = parser.parse_args()

    if args.test_generator:
        run_standalone_test()
    else:
        # Standalone browser run
        from main import load_config
        from browser import init_browser, verify_linkedin_login
        cfg = load_config()
        is_preview = not args.live
        driver = init_browser(cfg)
        try:
            if verify_linkedin_login(driver):
                engage_with_tech_posts(
                    driver,
                    cfg,
                    max_comments_override=args.max_comments,
                    preview_override=is_preview,
                    min_reactions_override=args.min_reactions,
                    sort_by_override=args.sort_by
                )
        finally:
            driver.quit()
