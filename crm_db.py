#!/usr/bin/env python3
"""
CRM Database Layer powered by DuckDB.
Manages your master professional network:
- 5,829 Connections (all_connections_master.csv)
- 1,515 Pending Sent Invitations (Invitations.csv)
- Auto-extracted Job Hirers & Recruiters (from job_applier.py)
- Auto-extracted Post Authors (from post_engager.py)

Provides:
- Robust multi-tier classification & prioritization (Scores 10 to 100)
- Cadence tracking (re-touch every 14-15 days or less)
- Zero-search safe interaction logging
"""

import os
import re
import logging
from datetime import datetime, timezone
import duckdb

logger = logging.getLogger("CRMDatabase")

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "network_crm.duckdb")

# Classification weights & tiers
TIER_BIG_TECH_RECRUITER = "BIG_TECH_RECRUITER"
TIER_RECRUITER = "RECRUITER"
TIER_DOMAIN_AUTHORITY = "DOMAIN_AUTHORITY"
TIER_SENIOR_DE = "SENIOR_DE"
TIER_PENDING_INVITE = "PENDING_INVITE"
TIER_PEER = "PEER"
TIER_GENERAL = "GENERAL"

BIG_TECH_COMPANIES = {
    "google", "amazon", "microsoft", "apple", "meta", "netflix",
    "uber", "adobe", "salesforce", "oracle", "nvidia", "snowflake",
    "databricks", "palantir", "linkedin"
}


def get_db_connection(db_path: str = DB_PATH) -> duckdb.DuckDBPyConnection:
    """Returns a connection to the DuckDB database, initializing tables if needed."""
    con = duckdb.connect(db_path)
    init_db_schema(con)
    return con


def init_db_schema(con: duckdb.DuckDBPyConnection):
    """Creates the people and interactions tables and indexes if they do not exist."""
    con.execute("""
        CREATE TABLE IF NOT EXISTS people (
            slug VARCHAR PRIMARY KEY,
            name VARCHAR,
            headline VARCHAR,
            company VARCHAR,
            position VARCHAR,
            profile_url VARCHAR,
            email VARCHAR,
            relationship_status VARCHAR, -- 'CONNECTION', 'PENDING_INVITE', 'JOB_HIRER', 'FEED_LEAD'
            category VARCHAR,            -- 'BIG_TECH_RECRUITER', 'RECRUITER', 'DOMAIN_AUTHORITY', 'SENIOR_DE', 'PEER', 'GENERAL'
            priority_score INTEGER,      -- 10 to 100
            connected_or_sent_at VARCHAR,
            last_visited_at TIMESTAMP,
            visit_count INTEGER DEFAULT 0,
            last_post_liked_at TIMESTAMP,
            like_count INTEGER DEFAULT 0,
            notes VARCHAR,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS interactions (
            id BIGINT PRIMARY KEY,
            person_slug VARCHAR,
            interaction_type VARCHAR, -- 'VISIT', 'LIKE_POST', 'APPLIED_JOB', 'DISCOVERED_HIRER'
            interacted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            context_url VARCHAR,
            details VARCHAR
        );
    """)

    con.execute("""
        CREATE SEQUENCE IF NOT EXISTS interaction_id_seq START 1;
    """)


def classify_person(headline: str, company: str = "", position: str = "", relationship_status: str = "CONNECTION") -> tuple[str, int]:
    """
    Classifies a profile into strategic tiers based on title, company, and role.
    Returns (category, priority_score).
    """
    hl = (headline or "").lower()
    co = (company or "").lower()
    po = (position or "").lower()
    combined = f"{hl} {co} {po}".strip()

    # Priority 1: Recruiters & Talent Acquisition (Scores 90 - 100)
    recruiter_kw = [
        "recruiter", "talent acquisition", "sourcer", "recruitment",
        "headhunter", "talent partner", "ta specialist", "ta partner",
        "talent lead", "talent manager", "people partner", "talent discovery",
        "hiring manager", "technical recruiter", "tech recruiter", "recruiting"
    ]
    is_recruiter = (
        any(k in hl or k in po for k in recruiter_kw)
        or hl.startswith("hr ") or po.startswith("hr ") or hl == "hr"
        or bool(re.search(r'\bta\b', hl)) or bool(re.search(r'\bhr\b', hl))
    )
    if is_recruiter:
        is_big_tech = any(b in combined for b in BIG_TECH_COMPANIES)
        if is_big_tech:
            return (TIER_BIG_TECH_RECRUITER, 100)
        return (TIER_RECRUITER, 90)

    # Priority 2: Domain Authority (VPs, AVPs, Directors, Heads of Engineering / Data / AI) (Score 80)
    authority_kw = [
        "vice president", "vp", "avp", "assistant vice president", "director of engineering",
        "director of data", "director data", "head of data", "head of engineering",
        "head of ai", "cto", "chief technology", "chief data", "cdo", "engineering director"
    ]
    if any(k in hl or k in po for k in authority_kw):
        return (TIER_DOMAIN_AUTHORITY, 80)

    # Priority 3: Senior Technical Leaders / Architects / Principal Data Engineers (Score 70)
    senior_kw = [
        "principal data engineer", "principal software engineer", "principal engineer",
        "data architect", "cloud architect", "solutions architect", "enterprise architect",
        "lead data engineer", "staff data engineer", "staff software engineer",
        "senior data engineer", "sr. data engineer", "sr data engineer", "lead engineer"
    ]
    if any(k in hl or k in po for k in senior_kw):
        return (TIER_SENIOR_DE, 70)

    # Priority 4: Pending Invitations (Warm leads awaiting acceptance) (Score 65)
    if relationship_status == "PENDING_INVITE":
        return (TIER_PENDING_INVITE, 65)

    # Priority 5: Job Hirers (Actively hiring decision makers on viewed job cards) (Score 85)
    if relationship_status == "JOB_HIRER":
        return (TIER_RECRUITER, 85)

    # Priority 6: Feed Hiring Leads (Authors sharing active hiring posts) (Score 60)
    if relationship_status == "FEED_LEAD":
        return (TIER_RECRUITER, 60)

    # Priority 7: Domain Peers (Data & Software Engineering Practitioners) (Score 50)
    peer_kw = [
        "data engineer", "software engineer", "data scientist", "data analyst",
        "pyspark", "databricks", "snowflake", "etl developer", "cloud engineer",
        "backend engineer", "full stack"
    ]
    if any(k in hl or k in po for k in peer_kw):
        return (TIER_PEER, 50)

    # Priority 8: General Audience (Score 10)
    return (TIER_GENERAL, 10)


def extract_clean_slug(url: str) -> str:
    """Extracts a normalized profile slug from a LinkedIn URL."""
    if not url:
        return ""
    m = re.search(r"linkedin\.com/in/([^/?#]+)", url)
    return m.group(1).strip().lower() if m else ""


def record_interaction(
    con: duckdb.DuckDBPyConnection = None,
    slug: str = "",
    interaction_type: str = "INTERACTION",
    context_url: str = "",
    details: str = ""
) -> bool:
    """Inserts a record into the interactions audit log."""
    if not slug:
        return False
    slug = slug.strip().lower()
    close_con = False
    if con is None:
        con = get_db_connection()
        close_con = True
    try:
        con.execute("""
            INSERT INTO interactions (id, person_slug, interaction_type, interacted_at, context_url, details)
            VALUES (nextval('interaction_id_seq'), ?, ?, now(), ?, ?);
        """, [slug, interaction_type, context_url, details])
        return True
    finally:
        if close_con:
            con.close()


def upsert_person(
    con: duckdb.DuckDBPyConnection = None,
    slug: str = "",
    name: str = "",
    headline: str = "",
    company: str = "",
    position: str = "",
    profile_url: str = "",
    email: str = "",
    relationship_status: str = "CONNECTION",
    connected_or_sent_at: str = "",
    notes: str = ""
) -> bool:
    """
    Inserts or updates a person record in DuckDB, applying classification logic.
    Preserves historical last_visited_at and visit counts on update.
    """
    if not slug:
        return False
    slug = slug.strip().lower()
    if not profile_url:
        profile_url = f"https://www.linkedin.com/in/{slug}/"

    category, priority_score = classify_person(headline, company, position, relationship_status)

    close_con = False
    if con is None:
        con = get_db_connection()
        close_con = True

    try:
        con.execute("""
            INSERT INTO people (
                slug, name, headline, company, position, profile_url, email,
                relationship_status, category, priority_score, connected_or_sent_at, notes, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, now())
            ON CONFLICT (slug) DO UPDATE SET
                name = CASE WHEN EXCLUDED.name IS NOT NULL AND EXCLUDED.name != '' THEN EXCLUDED.name ELSE people.name END,
                headline = CASE WHEN EXCLUDED.headline IS NOT NULL AND EXCLUDED.headline != '' THEN EXCLUDED.headline ELSE people.headline END,
                company = CASE WHEN EXCLUDED.company IS NOT NULL AND EXCLUDED.company != '' THEN EXCLUDED.company ELSE people.company END,
                position = CASE WHEN EXCLUDED.position IS NOT NULL AND EXCLUDED.position != '' THEN EXCLUDED.position ELSE people.position END,
                email = CASE WHEN EXCLUDED.email IS NOT NULL AND EXCLUDED.email != '' THEN EXCLUDED.email ELSE people.email END,
                relationship_status = CASE WHEN EXCLUDED.relationship_status IS NOT NULL AND EXCLUDED.relationship_status != '' THEN EXCLUDED.relationship_status ELSE people.relationship_status END,
                category = EXCLUDED.category,
                priority_score = EXCLUDED.priority_score,
                connected_or_sent_at = CASE WHEN EXCLUDED.connected_or_sent_at IS NOT NULL AND EXCLUDED.connected_or_sent_at != '' THEN EXCLUDED.connected_or_sent_at ELSE people.connected_or_sent_at END,
                notes = CASE WHEN EXCLUDED.notes IS NOT NULL AND EXCLUDED.notes != '' THEN EXCLUDED.notes ELSE people.notes END,
                updated_at = now();
        """, [
            slug, name, headline, company, position, profile_url,
            email, relationship_status, category, priority_score,
            connected_or_sent_at, notes
        ])
        return True
    finally:
        if close_con:
            con.close()


def is_connected_or_invited(slug_or_name: str, con: duckdb.DuckDBPyConnection = None) -> bool:
    """
    Checks if a person (by profile slug or exact full name) is already in the CRM
    with a relationship status of 'CONNECTION' or 'PENDING_INVITE'.
    """
    if not slug_or_name:
        return False
    target = slug_or_name.strip().lower()

    close_con = False
    if con is None:
        con = get_db_connection()
        close_con = True

    try:
        row = con.execute("""
            SELECT relationship_status FROM people
            WHERE slug = ? OR lower(name) = ?
            LIMIT 1;
        """, [target, target]).fetchone()
        if row and row[0] in ("CONNECTION", "PENDING_INVITE"):
            return True
        return False
    finally:
        if close_con:
            con.close()


def record_invitation_sent(
    slug: str,
    name: str = "",
    headline: str = "",
    profile_url: str = "",
    context_url: str = "",
    con: duckdb.DuckDBPyConnection = None
) -> bool:
    """
    Records a newly dispatched connection invitation into DuckDB CRM under 'PENDING_INVITE'.
    """
    if not slug:
        return False
    slug = slug.strip().lower()

    close_con = False
    if con is None:
        con = get_db_connection()
        close_con = True

    try:
        upsert_person(
            con=con,
            slug=slug,
            name=name,
            headline=headline,
            profile_url=profile_url or f"https://www.linkedin.com/in/{slug}/",
            relationship_status="PENDING_INVITE",
            connected_or_sent_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            notes=f"Auto-connected via hiring post | Context: {context_url or 'Direct'}"
        )
        record_interaction(
            con=con,
            slug=slug,
            interaction_type="SENT_INVITE",
            context_url=context_url,
            details=f"Sent connection invitation (without note) to {name or slug}"
        )
        return True
    finally:
        if close_con:
            con.close()


def record_invitation_withdrawn(
    slug_or_name: str,
    con: duckdb.DuckDBPyConnection = None
) -> bool:
    """
    Updates a person's relationship status to 'WITHDRAWN' in DuckDB CRM and logs the interaction.
    """
    if not slug_or_name:
        return False
    target = slug_or_name.strip().lower()

    close_con = False
    if con is None:
        con = get_db_connection()
        close_con = True

    try:
        row = con.execute("""
            SELECT slug, name FROM people
            WHERE slug = ? OR lower(name) = ?
            LIMIT 1;
        """, [target, target]).fetchone()

        if row:
            actual_slug = row[0]
            con.execute("""
                UPDATE people
                SET relationship_status = 'WITHDRAWN',
                    updated_at = now()
                WHERE slug = ?;
            """, [actual_slug])
            record_interaction(
                con=con,
                slug=actual_slug,
                interaction_type="WITHDREW_INVITE",
                details=f"Automatically withdrew stale invitation for {row[1] or actual_slug}"
            )
            return True
        return False
    finally:
        if close_con:
            con.close()


def record_visit(con: duckdb.DuckDBPyConnection = None, slug: str = "", post_liked: bool = False, context_url: str = ""):
    """Updates last_visited_at timestamp, visit count, and logs an interaction record."""
    if not slug:
        return
    slug = slug.strip().lower()

    close_con = False
    if con is None:
        con = get_db_connection()
        close_con = True

    try:
        con.execute("""
            UPDATE people
            SET last_visited_at = now(),
                visit_count = visit_count + 1,
                last_post_liked_at = CASE WHEN ? THEN now() ELSE last_post_liked_at END,
                like_count = CASE WHEN ? THEN like_count + 1 ELSE like_count END,
                updated_at = now()
            WHERE slug = ?;
        """, [post_liked, post_liked, slug])

        con.execute("""
            INSERT INTO interactions (id, person_slug, interaction_type, interacted_at, context_url, details)
            VALUES (nextval('interaction_id_seq'), ?, 'VISIT', now(), ?, ?);
        """, [slug, context_url, f"Visit completed. Post Liked: {'Yes' if post_liked else 'No'}"])
    finally:
        if close_con:
            con.close()


def get_profiles_due_for_touch(con: duckdb.DuckDBPyConnection = None, days_interval: int = 14, limit: int = 40) -> list[dict]:
    """
    Selects top priority profiles that have never been visited or have not been visited
    in the last `days_interval` days.
    Prioritizes:
    1. Big Tech Recruiters & Recruiters
    2. Domain Authorities (VPs, Heads, Directors)
    3. Senior DEs & Architects
    4. Pending connection requests (remind them to accept)
    5. Domain Peers
    """
    close_con = False
    if con is None:
        con = get_db_connection()
        close_con = True

    try:
        query = """
            SELECT slug, name, headline, company, position, profile_url, category, priority_score,
                   last_visited_at, visit_count,
                   date_diff('day', last_visited_at, CURRENT_TIMESTAMP) AS days_since_visit
            FROM people
            WHERE (last_visited_at IS NULL OR date_diff('day', last_visited_at, CURRENT_TIMESTAMP) >= ?)
            ORDER BY priority_score DESC,
                     last_visited_at ASC NULLS FIRST,
                     slug ASC
            LIMIT ?;
        """
        cur = con.execute(query, [days_interval, limit])
        cols = [desc[0] for desc in cur.description]
        rows = cur.fetchall()
        return [dict(zip(cols, row)) for row in rows]
    finally:
        if close_con:
            con.close()


def get_crm_stats(con: duckdb.DuckDBPyConnection = None) -> dict:
    """Returns a high-level summary of network size, categories, and visits."""
    close_con = False
    if con is None:
        con = get_db_connection()
        close_con = True

    try:
        total_people = con.execute("SELECT COUNT(*) FROM people").fetchone()[0]
        total_visited = con.execute("SELECT COUNT(*) FROM people WHERE last_visited_at IS NOT NULL").fetchone()[0]
        visited_last_14d = con.execute("""
            SELECT COUNT(*) FROM people
            WHERE last_visited_at IS NOT NULL AND date_diff('day', last_visited_at, CURRENT_TIMESTAMP) <= 14
        """).fetchone()[0]

        category_counts = con.execute("""
            SELECT category, COUNT(*) as cnt
            FROM people
            GROUP BY category
            ORDER BY cnt DESC
        """).fetchall()

        relationship_counts = con.execute("""
            SELECT relationship_status, COUNT(*) as cnt
            FROM people
            GROUP BY relationship_status
            ORDER BY cnt DESC
        """).fetchall()

        return {
            "total_people": total_people,
            "total_visited": total_visited,
            "visited_last_14d": visited_last_14d,
            "categories": {row[0]: row[1] for row in category_counts},
            "relationships": {row[0]: row[1] for row in relationship_counts}
        }
    finally:
        if close_con:
            con.close()
