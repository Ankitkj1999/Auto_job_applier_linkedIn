#!/usr/bin/env python3
"""
Zero-Search Warm Network CRM Touch Engine.
Visits high-priority connections and pending invitations directly from network_crm.duckdb.
- Zero search queries executed (protects Commercial Use Limit and account safety).
- Targets people due for a touchpoint (not visited in >= 14 days or never visited).
- Prioritizes Big Tech Recruiters, Talent Acquisition, Domain Authorities, and Pending Invites.
- Double-touch (profile visit notification + latest post like).
- Human-paced intervals (8s to 20s) with browser tab memory recycling.
"""

import os
import time
import random
import logging
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.common.by import By

from crm_db import get_db_connection, get_profiles_due_for_touch, record_visit, get_crm_stats
from browser import safe_get

logger = logging.getLogger("CRMNetworkTouch")


def recycle_tab(driver: WebDriver) -> bool:
    """Spawns a fresh tab and closes old ones to purge DOM and JS heap footprint."""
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
        logger.info("  [Tab Recycled] Fresh tab created to purge browser memory footprint.")
        return True
    except Exception as e:
        logger.warning(f"Could not recycle browser tab: {e}")
        return False


def like_first_recent_post(driver: WebDriver, profile_url: str) -> bool:
    """Attempts to like the most recent post on the user's activity feed."""
    try:
        like_buttons = driver.find_elements(
            By.XPATH,
            "//button[contains(@class, 'react-button__trigger') or "
            "contains(@aria-label, 'React Like') or "
            "contains(@aria-label, 'Like') or "
            "contains(@class, 'reactions-react-button') or "
            ".//svg[@id='thumbs-up-outline-small'] or "
            ".//svg[@id='thumbs-up-small']]"
        )

        for btn in like_buttons:
            try:
                aria_lbl = (btn.get_attribute("aria-label") or "").lower()
                aria_pressed = (btn.get_attribute("aria-pressed") or "").lower()

                # Already liked
                if "undo like" in aria_lbl or "unreact" in aria_lbl or aria_pressed == "true" or ("reaction button state: like" in aria_lbl):
                    return False

                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", btn)
                time.sleep(0.4)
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


def touch_profile(driver: WebDriver, profile_url: str) -> tuple[bool, bool]:
    """
    Direct single-pass visit to profile's recent activity:
    1. Triggers a 'viewed your profile' notification.
    2. Likes latest post to trigger a 'liked your post' notification.
    """
    try:
        activity_url = profile_url.rstrip("/") + "/recent-activity/all/"
        loaded = safe_get(driver, activity_url, timeout=25)
        if not loaded:
            # Fallback to base profile URL
            safe_get(driver, profile_url, timeout=25)

        time.sleep(random.uniform(1.5, 2.5))
        scroll_y = random.randint(600, 950)
        driver.execute_script(f"window.scrollBy({{top: {scroll_y}, behavior: 'smooth'}});")
        time.sleep(random.uniform(1.0, 1.6))

        post_liked = like_first_recent_post(driver, profile_url)
        return True, post_liked
    except Exception as e:
        logger.warning(f"Error touching profile {profile_url}: {e}")
        return False, False


def run_crm_network_touch(driver: WebDriver, config: dict, max_profiles: int = 5, days_interval: int = 14) -> int:
    """
    Main CRM Touch Runner.
    Extracts high-value targets from DuckDB and touches them safely.
    Respects strict profile scraping safeguards to prevent account restrictions.
    """
    guardrails = config.get("safety_guardrails", {})
    if guardrails.get("profile_scraping_disabled", False):
        logger.warning("⚠️ CRM Network Touch skipped: profile_scraping_disabled is enabled to protect your LinkedIn account from profile access limits.")
        return 0

    max_daily = guardrails.get("max_profile_views_daily", max_profiles)
    effective_limit = min(max_profiles, max_daily)

    from post_engager import check_for_linkedin_restrictions
    if check_for_linkedin_restrictions(driver):
        logger.critical("🚨 LinkedIn restriction detected before running CRM touch. Aborting.")
        return 0

    con = get_db_connection()
    try:
        profiles_due = get_profiles_due_for_touch(con, days_interval=days_interval, limit=effective_limit)

        if not profiles_due:
            logger.info("All CRM profiles have been touched recently! No profiles due for re-touch today.")
            return 0

        logger.info("=" * 60)
        logger.info(f"STARTING SAFE ZERO-SEARCH CRM RE-TOUCH (Target: {len(profiles_due)} profiles)")
        logger.info(f"Touch Cadence: <= {days_interval} days | Max Profiles/Run: {max_profiles}")
        logger.info("=" * 60)

        touched_count = 0
        pause_min = float(config.get("settings", {}).get("pause_between_visits_min_sec", 15.0))
        pause_max = float(config.get("settings", {}).get("pause_between_visits_max_sec", 30.0))

        for idx, person in enumerate(profiles_due, 1):
            if check_for_linkedin_restrictions(driver):
                logger.critical("🚨 LinkedIn restriction detected mid-run. Halting CRM touch immediately.")
                break

            slug = person["slug"]
            name = person["name"] or slug
            headline = (person["headline"] or person["position"] or "")[:50]
            cat = person["category"]
            score = person["priority_score"]
            url = person["profile_url"]
            days = person["days_since_visit"]
            days_str = f"{days}d ago" if days is not None else "Never"

            logger.info(f"[{idx}/{len(profiles_due)}] [{cat} | Score: {score}] Touching: {name} ({headline}) | Last: {days_str}")
            visited, post_liked = touch_profile(driver, url)

            if visited:
                touched_count += 1
                record_visit(con, slug=slug, post_liked=post_liked, context_url=url)
                logger.info(f"  ✓ Touch recorded in CRM for {name} (Post Liked: {'Yes' if post_liked else 'No'})")

            # Recycle tab every 20 profiles
            if idx % 20 == 0:
                recycle_tab(driver)

            # Human pause
            r = random.random()
            if r < 0.80:
                delay = random.uniform(pause_min, pause_max)
            else:
                delay = random.uniform(15.0, 24.0)
                logger.info(f"  (Natural human pause: {delay:.1f}s)")
            time.sleep(delay)

        logger.info("=" * 60)
        logger.info(f"CRM NETWORK RE-TOUCH COMPLETE: Successfully touched {touched_count} priority profiles.")
        logger.info("All interaction history persisted to DuckDB (network_crm.duckdb).")
        logger.info("=" * 60)

        return touched_count
    finally:
        con.close()
