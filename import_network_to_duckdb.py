#!/usr/bin/env python3
"""
Imports all master network sources into DuckDB (network_crm.duckdb):
1. all_connections_master.csv (5,829 Connections)
2. Invitations.csv (1,515 Pending Sent Invites)
3. visited_profiles.csv & network_growth.csv (Historical visit logs & timestamps)
"""

import os
import csv
import re
import logging
from datetime import datetime
from crm_db import get_db_connection, upsert_person, record_visit

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("CRMImporter")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONNECTIONS_CSV = os.path.join(BASE_DIR, "all_connections_master.csv")
INVITATIONS_CSV = os.environ.get(
    "LINKEDIN_INVITATIONS_CSV",
    os.path.join(BASE_DIR, "linkedin_export", "Invitations.csv"),
)
VISITED_PROFILES_CSV = os.path.join(BASE_DIR, "visited_profiles.csv")
NETWORK_GROWTH_CSV = os.path.join(BASE_DIR, "network_growth.csv")


def import_connections(con):
    if not os.path.isfile(CONNECTIONS_CSV):
        logger.warning(f"File not found: {CONNECTIONS_CSV}")
        return 0

    count = 0
    with open(CONNECTIONS_CSV, "r", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for r in reader:
            slug = (r.get("Slug") or "").strip().lower()
            if not slug:
                continue
            name = (r.get("Name") or "").strip()
            headline = (r.get("Title") or "").strip()
            company = (r.get("Company") or "").strip()
            position = (r.get("Position") or "").strip()
            url = (r.get("Profile URL") or "").strip()
            email = (r.get("Email") or "").strip()
            connected_on = (r.get("Connected On") or "").strip()

            upsert_person(
                con=con,
                slug=slug,
                name=name,
                headline=headline,
                company=company,
                position=position,
                profile_url=url,
                email=email,
                relationship_status="CONNECTION",
                connected_or_sent_at=connected_on
            )
            count += 1
    logger.info(f"Imported/Updated {count:,} connections from {CONNECTIONS_CSV}")
    return count


def import_pending_invitations(con):
    if not os.path.isfile(INVITATIONS_CSV):
        logger.warning(f"File not found: {INVITATIONS_CSV}")
        return 0

    # Get set of current connections to avoid downgrading accepted connections
    res = con.execute("SELECT slug FROM people WHERE relationship_status = 'CONNECTION'").fetchall()
    connection_slugs = set(row[0] for row in res)

    count = 0
    with open(INVITATIONS_CSV, "r", encoding="utf-8", errors="ignore") as f:
        reader = csv.reader(f)
        next(reader, None)
        for r in reader:
            if len(r) >= 7 and r[4].strip() == "OUTGOING":
                to_name = r[1].strip()
                sent_at = r[2].strip()
                invitee_url = r[6].strip()
                m = re.search(r"linkedin\.com/in/([^/?#]+)", invitee_url)
                slug = m.group(1).strip().lower() if m else ""

                if slug and slug not in connection_slugs:
                    upsert_person(
                        con=con,
                        slug=slug,
                        name=to_name,
                        headline="Invited Professional (Pending Accept)",
                        profile_url=invitee_url,
                        relationship_status="PENDING_INVITE",
                        connected_or_sent_at=sent_at,
                        notes="Invitation sent, awaiting acceptance"
                    )
                    count += 1
    logger.info(f"Imported {count:,} pending sent invitations from {INVITATIONS_CSV}")
    return count


def import_historical_visits(con):
    """Backfills past interaction timestamps from visited_profiles.csv and network_growth.csv."""
    visited_map = {}

    # 1. visited_profiles.csv
    if os.path.isfile(VISITED_PROFILES_CSV):
        try:
            with open(VISITED_PROFILES_CSV, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.reader(f)
                for r in reader:
                    if len(r) >= 2:
                        date_str = r[0].strip()
                        slug = r[1].strip().lower()
                        if slug and len(date_str) >= 10:
                            try:
                                dt = datetime.strptime(date_str[:19], "%Y-%m-%d %H:%M:%S")
                                if slug not in visited_map or dt > visited_map[slug]:
                                    visited_map[slug] = dt
                            except Exception:
                                pass
        except Exception as e:
            logger.warning(f"Error parsing {VISITED_PROFILES_CSV}: {e}")

    # 2. network_growth.csv
    if os.path.isfile(NETWORK_GROWTH_CSV):
        try:
            with open(NETWORK_GROWTH_CSV, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.reader(f)
                for r in reader:
                    if len(r) >= 2:
                        date_str = r[0].strip()
                        slug = r[1].strip().lower()
                        if slug and len(date_str) >= 10:
                            try:
                                dt = datetime.strptime(date_str[:19], "%Y-%m-%d %H:%M:%S")
                                if slug not in visited_map or dt > visited_map[slug]:
                                    visited_map[slug] = dt
                            except Exception:
                                pass
        except Exception as e:
            logger.warning(f"Error parsing {NETWORK_GROWTH_CSV}: {e}")

    updated = 0
    for slug, dt in visited_map.items():
        res = con.execute("UPDATE people SET last_visited_at = ?, visit_count = 1 WHERE slug = ?", [dt, slug])
        if res.rowcount > 0:
            updated += 1

    logger.info(f"Backfilled historical visit dates for {updated:,} people.")


def main():
    con = get_db_connection()
    logger.info("Initializing DuckDB CRM database migration...")
    import_connections(con)
    import_pending_invitations(con)
    import_historical_visits(con)

    from crm_db import get_crm_stats
    stats = get_crm_stats(con)
    logger.info("================ CRM DATABASE SUMMARY ================")
    logger.info(f"Total Profiles in CRM: {stats['total_people']:,}")
    logger.info(f"Profiles Visited: {stats['total_visited']:,}")
    logger.info(f"Relationships: {stats['relationships']}")
    logger.info("Categories Breakdown:")
    for cat, count in stats["categories"].items():
        logger.info(f"  - {cat}: {count:,}")
    logger.info("======================================================")


if __name__ == "__main__":
    main()
