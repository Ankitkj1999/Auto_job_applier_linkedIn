#!/usr/bin/env python3
"""
LinkedIn Automated Invitation Hygiene & Smart Auto-Connect Manager.

Features:
1. Auto-Withdrawal of Stale Invitations:
   - Scans sent invitations on https://www.linkedin.com/mynetwork/invitation-manager/sent/
   - Identifies invitations older than threshold (default: 21 days)
   - Automatically clicks 'Withdraw' and confirms modal
   - Updates DuckDB CRM status to 'WITHDRAWN' and logs to CSV
   - Zero manual intervention required

2. High-Conversion Auto-Connect for Hiring Post Authors:
   - Checks DuckDB CRM and DOM badges to verify author is not already 1st degree or pending
   - Sends connection request with 'Send without a note' (preserving the 5-10 monthly note quota)
   - Enforces daily limits (e.g. 10/day) and randomized human anti-bot delays (5.5 - 9.5s)
   - Handles email requirement and weekly limit detection gracefully
"""

import os
import re
import csv
import time
import random
import logging
from datetime import datetime
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from browser import safe_get
from profile_visitor import recycle_browser_tab, recover_crashed_tab
from crm_db import (
    extract_clean_slug,
    is_connected_or_invited,
    record_invitation_sent,
    record_invitation_withdrawn,
    record_interaction
)

logger = logging.getLogger("LinkedInBot")

SENT_INVITATIONS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sent_invitations.csv")
WITHDRAWN_INVITATIONS_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "withdrawn_invitations.csv")


def init_sent_invitations_csv():
    """Initializes sent_invitations.csv if it does not exist."""
    if not os.path.isfile(SENT_INVITATIONS_CSV):
        with open(SENT_INVITATIONS_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Timestamp", "Name", "Profile URL", "Context URL", "Note Sent", "Status"])


def init_withdrawn_invitations_csv():
    """Initializes withdrawn_invitations.csv if it does not exist."""
    if not os.path.isfile(WITHDRAWN_INVITATIONS_CSV):
        with open(WITHDRAWN_INVITATIONS_CSV, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Timestamp", "Name", "Headline", "Profile URL", "Days Pending", "Status"])


def record_sent_invite_csv(name: str, profile_url: str, context_url: str = "", note_sent: bool = False):
    """Appends sent invitation details to sent_invitations.csv."""
    init_sent_invitations_csv()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(SENT_INVITATIONS_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([now_str, name, profile_url, context_url, "Yes" if note_sent else "No", "SENT"])
    except Exception as e:
        logger.warning(f"Could not write to sent_invitations.csv: {e}")


def record_withdrawn_invite_csv(name: str, headline: str, profile_url: str, days_pending: int):
    """Appends withdrawn invitation details to withdrawn_invitations.csv."""
    init_withdrawn_invitations_csv()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(WITHDRAWN_INVITATIONS_CSV, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([now_str, name, headline, profile_url, days_pending, "WITHDRAWN"])
    except Exception as e:
        logger.warning(f"Could not write to withdrawn_invitations.csv: {e}")


def count_invitations_sent_today() -> int:
    """Counts how many invitations have been successfully sent today from sent_invitations.csv."""
    init_sent_invitations_csv()
    today_str = datetime.now().strftime("%Y-%m-%d")
    count = 0
    try:
        if os.path.isfile(SENT_INVITATIONS_CSV):
            with open(SENT_INVITATIONS_CSV, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.reader(f)
                header = next(reader, None)
                for row in reader:
                    if row and len(row) > 0 and str(row[0]).startswith(today_str):
                        count += 1
    except Exception as e:
        logger.debug(f"Error reading sent_invitations.csv: {e}")
    return count


def count_invitations_sent_this_week() -> int:
    """Counts how many invitations have been successfully sent in the past 7 rolling days from sent_invitations.csv."""
    init_sent_invitations_csv()
    count = 0
    now = datetime.now()
    try:
        if os.path.isfile(SENT_INVITATIONS_CSV):
            with open(SENT_INVITATIONS_CSV, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.reader(f)
                header = next(reader, None)
                for row in reader:
                    if row and len(row) > 0 and row[0]:
                        try:
                            dt = datetime.strptime(str(row[0])[:19], "%Y-%m-%d %H:%M:%S")
                            if (now - dt).total_seconds() <= 7 * 86400:
                                count += 1
                        except Exception:
                            pass
    except Exception as e:
        logger.debug(f"Error reading sent_invitations.csv: {e}")
    return count


# ---------------------------------------------------------------------------
# Relative Time Parser (Pure & Unit-Tested)
# ---------------------------------------------------------------------------

def parse_relative_time_days(text: str) -> int:
    """
    Parses LinkedIn's sent timestamp text into approximate integer days.
    Examples:
      - 'Sent 1 day ago' -> 1
      - 'Sent 3 days ago' -> 3
      - 'Sent 1 week ago' -> 7
      - 'Sent 3 weeks ago' -> 21
      - 'Sent 1 month ago' -> 30
      - 'Sent 2 months ago' -> 60
      - 'Sent 1 year ago' -> 365
      - 'Yesterday' -> 1
      - 'Today' / 'hours ago' -> 0
    Returns -1 if unparseable.
    """
    if not text:
        return -1
    t = text.lower().strip()

    if "today" in t or "hour" in t or "minute" in t or "just now" in t:
        return 0
    if "yesterday" in t:
        return 1

    # Match: (number) (day|week|month|year)[s] [ago]
    m = re.search(r'(\d+)\s*(day|week|month|year)s?', t)
    if not m:
        return -1

    count = int(m.group(1))
    unit = m.group(2)

    if unit == "day":
        return count
    elif unit == "week":
        return count * 7
    elif unit == "month":
        return count * 30
    elif unit == "year":
        return count * 365

    return -1


# ---------------------------------------------------------------------------
# 1. Automated Stale Invitation Withdrawer
# ---------------------------------------------------------------------------

def withdraw_stale_invitations(
    driver: WebDriver,
    max_withdraw: int = 15,
    older_than_days: int = 21,
    dry_run: bool = False
) -> dict:
    """
    Navigates to LinkedIn's Sent Invitations Manager and automatically withdraws
    invitations older than `older_than_days` without requiring manual intervention.
    """
    logger.info("============================================================")
    logger.info("   STARTING AUTOMATED INVITATION HYGIENE (STALE WITHDRAWAL)  ")
    logger.info(f"   Target Limit: Max {max_withdraw} Withdrawals | Threshold: >= {older_than_days} Days Old")
    logger.info("============================================================")

    url = "https://www.linkedin.com/mynetwork/invitation-manager/sent/"
    logger.info(f"Navigating to Sent Invitations: {url}")
    safe_get(driver, url)
    time.sleep(random.uniform(3.5, 5.0))

    # Switch to People tab if not default
    try:
        people_tabs = driver.find_elements(
            By.XPATH,
            "//button[contains(., 'People') and (contains(@aria-label, 'People') or contains(@class, 'artdeco-pill'))]"
        )
        if people_tabs and "active" not in (people_tabs[0].get_attribute("class") or "").lower():
            people_tabs[0].click()
            time.sleep(2.0)
    except Exception:
        pass

    withdrawn_count = 0
    scanned_count = 0
    skipped_recent = 0

    card_xpath = (
        "//div[@role='listitem'] | "
        "//li[contains(@class, 'invitation-card')] | "
        "//div[contains(@class, 'invitation-card')] | "
        "//li[.//button[contains(@aria-label, 'Withdraw') or contains(., 'Withdraw')]] | "
        "//li[.//a[contains(@aria-label, 'Withdraw') or contains(., 'Withdraw')]]"
    )

    modal_confirm_xpath = (
        "//dialog[@open]//button[contains(., 'Withdraw') or contains(@aria-label, 'Withdraw') or @data-testid='dialog-primary-action'] | "
        "//div[contains(@class, 'artdeco-modal')]//button[contains(@class, 'artdeco-button--primary') and (contains(., 'Withdraw') or .//span[contains(text(), 'Withdraw')])] | "
        "//div[@role='dialog']//button[contains(., 'Withdraw') and not(contains(., 'Cancel'))] | "
        "//div[@role='dialog']//a[contains(., 'Withdraw') and not(contains(., 'Cancel'))] | "
        "//button[contains(@data-control-name, 'withdraw_invitation_confirm')]"
    )

    modal_dismiss_xpath = (
        "//dialog[@open]//button[contains(@aria-label, 'Dismiss') or contains(., 'Cancel') or contains(@class, 'artdeco-modal__dismiss')] | "
        "//div[contains(@class, 'artdeco-modal')]//button[contains(@aria-label, 'Dismiss') or contains(., 'Cancel')]"
    )

    # Normalize threshold (e.g. 91 days corresponds to LinkedIn's '3 months ago' which is 90 days)
    effective_threshold = 90 if older_than_days == 91 else older_than_days

    # -----------------------------------------------------------------------
    # Phase 1: Dynamic Traversal to Stale Invitation Boundary
    # -----------------------------------------------------------------------
    logger.info(f"Scanning invitations to locate stale boundary (>= {older_than_days} days, effective: {effective_threshold}d)...")
    max_traversal_scrolls = 200
    traversal_idx = 0
    reached_boundary = False
    stalled_scroll_count = 0

    while traversal_idx < max_traversal_scrolls:
        cards = driver.find_elements(By.XPATH, card_xpath)
        if not cards:
            logger.info("No sent invitations found on page.")
            break

        # Check age of the bottommost cards in the currently loaded set
        last_days = -1
        last_time_str = ""
        for c in reversed(cards[-5:]):
            try:
                lines = [l.strip() for l in c.text.split("\n") if l.strip()]
                for l in lines:
                    if "sent" in l.lower() or "ago" in l.lower() or "yesterday" in l.lower() or "today" in l.lower():
                        d = parse_relative_time_days(l)
                        if d >= 0:
                            last_days = d
                            last_time_str = l
                            break
                if last_days >= 0:
                    break
            except Exception:
                continue

        traversal_idx += 1

        if traversal_idx % 5 == 0 or last_days >= effective_threshold:
            logger.info(f"  [Traversing] Scroll #{traversal_idx:2d} | Loaded {len(cards):4d} cards | Oldest visible: '{last_time_str}' (~{last_days}d ago)")

        if last_days >= effective_threshold:
            logger.info(f"Reached stale invitation boundary at card #{len(cards)} ('{last_time_str}' ~{last_days}d pending).")
            reached_boundary = True
            # Scroll down a few more times to load a healthy batch of stale cards
            for _ in range(4):
                cards = driver.find_elements(By.XPATH, card_xpath)
                if cards:
                    driver.execute_script("arguments[0].scrollIntoView({behavior: 'auto', block: 'end'});", cards[-1])
                    time.sleep(1.0)
            break

        # Scroll down to reveal older invitations
        prev_len = len(cards)
        driver.execute_script("arguments[0].scrollIntoView({behavior: 'auto', block: 'end'});", cards[-1])
        time.sleep(random.uniform(0.9, 1.2))

        new_cards = driver.find_elements(By.XPATH, card_xpath)
        if len(new_cards) == prev_len:
            stalled_scroll_count += 1
            if stalled_scroll_count >= 3:
                logger.info(f"Reached end of sent invitations ({len(cards)} total invitations in account).")
                break
        else:
            stalled_scroll_count = 0

    if not reached_boundary and last_days < effective_threshold:
        logger.info("============================================================")
        logger.info(f"HYGIENE COMPLETE: Scanned {len(cards)} invitations in account.")
        logger.info(f"Oldest invitation found is '{last_time_str}' (~{last_days}d old). No invitations older than {older_than_days} days exist.")
        logger.info("============================================================\n")
        return {
            "withdrawn": 0,
            "scanned": len(cards),
            "skipped_recent": len(cards)
        }

    # -----------------------------------------------------------------------
    # Phase 2A: Dry-Run Inspection
    # -----------------------------------------------------------------------
    if dry_run:
        cards = driver.find_elements(By.XPATH, card_xpath)
        logger.info(f"[DRY RUN] Inspecting loaded cards (from oldest upwards) for invitations >= {older_than_days} days old...")
        for card in reversed(cards):
            if withdrawn_count >= max_withdraw:
                break
            try:
                if not card.is_displayed():
                    continue
                scanned_count += 1
                name = "Unknown"
                try:
                    name_elem = card.find_elements(By.XPATH, ".//a[contains(@href, '/in/') and not(contains(@href, '/overlay/'))]")
                    if name_elem:
                        txt = name_elem[0].text.strip()
                        if txt:
                            name = txt.split("\n")[0].strip()
                except Exception:
                    pass
                lines = [l.strip() for l in card.text.split("\n") if l.strip()]
                if name == "Unknown" and lines:
                    name = lines[0]

                time_str = ""
                for l in lines:
                    if "sent" in l.lower() or "ago" in l.lower() or "yesterday" in l.lower() or "today" in l.lower():
                        time_str = l
                        break
                days_pending = parse_relative_time_days(time_str)
                if days_pending < effective_threshold:
                    # Invitations above this are strictly newer; terminate scan
                    break
                logger.info(f"  [DRY RUN] Would withdraw: {name} (Pending: {days_pending}d >= {older_than_days}d)")
                withdrawn_count += 1
            except Exception:
                continue

        logger.info("============================================================")
        logger.info(f"DRY RUN COMPLETE: Would withdraw {withdrawn_count} invitations (Scanned: {scanned_count}, Kept Active: {skipped_recent})")
        logger.info("============================================================\n")
        return {
            "withdrawn": withdrawn_count,
            "scanned": scanned_count,
            "skipped_recent": skipped_recent
        }

    # -----------------------------------------------------------------------
    # Phase 2B: Live Stale Invitation Withdrawal (Oldest First)
    # -----------------------------------------------------------------------
    processed_slugs = set()
    scroll_attempts = 0
    max_scroll_attempts = 10

    while withdrawn_count < max_withdraw and scroll_attempts < max_scroll_attempts:
        cards = driver.find_elements(By.XPATH, card_xpath)
        if not cards:
            logger.info("No sent invitations found on page.")
            break

        target_found_in_batch = False

        # Process in reverse order (oldest loaded invitations first)
        for card in reversed(cards):
            if withdrawn_count >= max_withdraw:
                break

            try:
                if not card.is_displayed():
                    continue

                scanned_count += 1

                # Extract recipient name & profile
                name = "Unknown"
                profile_url = ""
                headline = ""

                try:
                    name_elem = card.find_elements(
                        By.XPATH,
                        ".//a[contains(@href, '/in/') and not(contains(@href, '/overlay/'))]"
                    )
                    if name_elem:
                        profile_url = name_elem[0].get_attribute("href") or ""
                        txt = name_elem[0].text.strip()
                        if txt:
                            name = txt.split("\n")[0].strip()
                except Exception:
                    pass

                lines = [l.strip() for l in card.text.split("\n") if l.strip()]
                if name == "Unknown" and lines:
                    name = lines[0]

                for l in lines[1:]:
                    if l != name and not l.startswith("Sent") and l != "Withdraw" and len(l) > 10:
                        headline = l
                        break

                slug = extract_clean_slug(profile_url) or name
                if slug in processed_slugs:
                    continue

                # Extract time text badge
                time_str = ""
                try:
                    time_elems = card.find_elements(
                        By.XPATH,
                        ".//time | .//span[contains(@class, 'time-badge') or contains(text(), 'ago') or contains(text(), 'Sent') or contains(text(), 'minute') or contains(text(), 'hour') or contains(text(), 'day') or contains(text(), 'week') or contains(text(), 'month')]"
                    )
                    for te in time_elems:
                        t = te.text.strip()
                        if t and ("ago" in t.lower() or "sent" in t.lower() or "yesterday" in t.lower() or "today" in t.lower()):
                            time_str = t
                            break
                except Exception:
                    pass

                if not time_str:
                    for l in lines:
                        if "sent" in l.lower() or "ago" in l.lower():
                            time_str = l
                            break

                days_pending = parse_relative_time_days(time_str)

                # If recent (< effective_threshold), invitations above this are strictly newer!
                if days_pending < effective_threshold:
                    skipped_recent += 1
                    logger.debug(f"  [Boundary Reached] {name}: Sent {days_pending}d ago (< {older_than_days}d threshold). Halting scan upward.")
                    break

                # Locate Withdraw button/link on card
                withdraw_btns = card.find_elements(
                    By.XPATH,
                    ".//a[contains(@aria-label, 'Withdraw') or contains(., 'Withdraw')] | "
                    ".//button[contains(@aria-label, 'Withdraw') or contains(., 'Withdraw')]"
                )
                if not withdraw_btns:
                    continue

                w_btn = withdraw_btns[0]
                driver.execute_script("arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});", w_btn)
                time.sleep(random.uniform(0.6, 1.2))

                # Click Withdraw button on card
                driver.execute_script("arguments[0].click();", w_btn)
                time.sleep(random.uniform(1.0, 1.8))

                # Handle Confirmation Modal
                try:
                    modal_confirm_btn = WebDriverWait(driver, 4).until(
                        EC.element_to_be_clickable((By.XPATH, modal_confirm_xpath))
                    )
                    driver.execute_script("arguments[0].click();", modal_confirm_btn)
                    withdrawn_count += 1
                    target_found_in_batch = True
                    processed_slugs.add(slug)

                    record_invitation_withdrawn(slug)
                    record_withdrawn_invite_csv(name, headline, profile_url, days_pending)

                    logger.info(f"  ✓ [{withdrawn_count}/{max_withdraw}] Withdrew stale invitation: {name} (Pending: {days_pending}d)")
                    time.sleep(random.uniform(3.0, 5.0))
                    # Break out to re-query fresh cards since DOM was altered
                    break
                except Exception as me:
                    logger.warning(f"Could not confirm withdrawal modal for {name}: {me}")
                    try:
                        dismiss = driver.find_elements(By.XPATH, modal_dismiss_xpath)
                        if dismiss:
                            driver.execute_script("arguments[0].click();", dismiss[0])
                    except Exception:
                        pass
                    processed_slugs.add(slug)
                    break

            except Exception as e:
                logger.debug(f"Error inspecting invitation card: {e}")
                continue

        # If no actionable stale card was processed in this batch, scroll down to load older invites
        if not target_found_in_batch and withdrawn_count < max_withdraw:
            cards = driver.find_elements(By.XPATH, card_xpath)
            if cards:
                prev_len = len(cards)
                driver.execute_script("arguments[0].scrollIntoView({behavior: 'auto', block: 'end'});", cards[-1])
                time.sleep(random.uniform(1.2, 2.0))
                new_cards = driver.find_elements(By.XPATH, card_xpath)
                if len(new_cards) == prev_len:
                    scroll_attempts += 1
                else:
                    scroll_attempts = 0

    logger.info("============================================================")
    logger.info(f"HYGIENE COMPLETE: Withdrew {withdrawn_count} stale invitations (Scanned: {scanned_count}, Kept Active: {skipped_recent})")
    logger.info("All updates recorded in network_crm.duckdb and withdrawn_invitations.csv")
    logger.info("============================================================\n")

    return {
        "withdrawn": withdrawn_count,
        "scanned": scanned_count,
        "skipped_recent": skipped_recent
    }


# ---------------------------------------------------------------------------
# 2. Smart Hiring Post Auto-Connect
# ---------------------------------------------------------------------------

def send_connection_request(
    driver: WebDriver,
    profile_url: str,
    author_name: str = "",
    headline: str = "",
    send_note: bool = False,
    context_url: str = "",
    daily_limit: int = 25
) -> tuple[bool, str]:
    """
    Safely sends a LinkedIn connection request to a profile:
    - Navigates to the profile URL
    - Checks 1st degree badges to verify not already connected
    - Locates Connect button (primary or under 'More')
    - Clicks 'Send without a note' to avoid consuming monthly custom note quotas
    - Detects email verification or weekly limit dialogs gracefully
    - Records to DuckDB CRM and sent_invitations.csv
    Returns (success: bool, status_reason: str).
    """
    if not profile_url:
        return False, "no_profile_url"

    from post_engager import check_for_linkedin_restrictions
    if check_for_linkedin_restrictions(driver):
        logger.critical("🚨 LinkedIn restriction detected before opening profile for invitation. Aborting.")
        return False, "account_restricted"

    sent_today = count_invitations_sent_today()
    if sent_today >= daily_limit:
        logger.info(f"  [Daily Ceiling] Maximum daily connection invitations reached ({sent_today}/{daily_limit}). Skipping connection.")
        return False, "daily_limit_reached"

    slug = extract_clean_slug(profile_url)
    if not slug or slug in {"me", "unavailable"}:
        return False, "invalid_slug"

    # Pre-check DuckDB CRM to avoid unnecessary page navigation
    if is_connected_or_invited(slug):
        logger.debug(f"  [CRM Check] {author_name or slug} is already marked as CONNECTION or PENDING_INVITE in CRM. Skipping.")
        return False, "already_in_crm"

    logger.info(f"Opening recruiter profile to connect: {author_name or slug} ({profile_url})")
    safe_get(driver, profile_url)
    time.sleep(random.uniform(3.5, 5.0))

    # 1. Check if already 1st degree or pending on live page
    try:
        badges = driver.find_elements(
            By.XPATH,
            "//span[contains(@class, 'dist-value') and contains(text(), '1st')] | "
            "//span[contains(@class, 'visually-hidden') and contains(text(), '1st degree connection')]"
        )
        if badges:
            logger.info(f"  [Skip] {author_name or slug} is already a 1st degree connection.")
            return False, "already_connected"
    except Exception:
        pass

    try:
        pending_btn = driver.find_elements(
            By.XPATH,
            "//button[contains(@aria-label, 'Pending') or .//span[text()='Pending']]"
        )
        if pending_btn and pending_btn[0].is_displayed():
            logger.info(f"  [Skip] Connection request already pending for {author_name or slug}.")
            return False, "already_pending"
    except Exception:
        pass

    # 2. Locate Connect Button
    connect_btn = None

    # Option A: Primary Action Button on profile top card
    try:
        primary_btns = driver.find_elements(
            By.XPATH,
            "//div[contains(@class, 'ph5')]//button[contains(@aria-label, 'Invite') or contains(@aria-label, 'to connect') or (.//span[text()='Connect'])] | "
            "//main//section//button[contains(@aria-label, 'Invite') or .//span[text()='Connect']]"
        )
        for btn in primary_btns:
            if btn.is_displayed():
                btn_text = (btn.text or "").strip().lower()
                aria = (btn.get_attribute("aria-label") or "").lower()
                if "connect" in btn_text or "invite" in aria or "to connect" in aria:
                    connect_btn = btn
                    break
    except Exception:
        pass

    # Option B: Hidden inside 'More' / '...' dropdown menu
    if not connect_btn:
        try:
            more_btns = driver.find_elements(
                By.XPATH,
                "//div[contains(@class, 'ph5')]//button[contains(@aria-label, 'More actions') or contains(@aria-label, 'More') and contains(@class, 'artdeco-dropdown__trigger')] | "
                "//main//section//button[contains(@aria-label, 'More actions')]"
            )
            if more_btns and more_btns[0].is_displayed():
                driver.execute_script("arguments[0].click();", more_btns[0])
                time.sleep(random.uniform(0.8, 1.4))

                dropdown_connect = driver.find_elements(
                    By.XPATH,
                    "//div[contains(@class, 'artdeco-dropdown__content')]//div[contains(@aria-label, 'Invite') or contains(@aria-label, 'to connect') or .//span[text()='Connect']] | "
                    "//div[contains(@class, 'artdeco-dropdown__content')]//li[contains(., 'Connect')]"
                )
                if dropdown_connect and dropdown_connect[0].is_displayed():
                    connect_btn = dropdown_connect[0]
        except Exception:
            pass

    if not connect_btn:
        logger.info(f"  [Notice] No Connect button found for {author_name or slug} (Profile may allow Follow/InMail only).")
        return False, "no_connect_button"

    # 3. Click Connect button
    try:
        driver.execute_script("arguments[0].click();", connect_btn)
        time.sleep(random.uniform(1.2, 2.0))
    except Exception as e:
        logger.warning(f"Could not click Connect button for {author_name or slug}: {e}")
        return False, "click_failed"

    # 4. Handle Modal Flow
    try:
        # Check for Weekly Invitation Limit dialog
        limit_dialogs = driver.find_elements(
            By.XPATH,
            "//div[contains(@class, 'artdeco-modal')]//*[contains(text(), 'weekly invitation limit') or contains(text(), 'reached the weekly')]"
        )
        if limit_dialogs:
            logger.warning("  ⚠️ LINKEDIN WEEKLY INVITATION LIMIT REACHED! Stopping connection requests for this run.")
            dismiss = driver.find_elements(By.XPATH, "//div[contains(@class, 'artdeco-modal')]//button[contains(@aria-label, 'Dismiss') or .//span[text()='Got it']]")
            if dismiss:
                dismiss[0].click()
            return False, "weekly_limit_reached"

        # Check for Email Verification prompt ("To verify you know this person, please enter their email")
        email_prompt = driver.find_elements(
            By.XPATH,
            "//div[contains(@class, 'artdeco-modal')]//*[contains(text(), 'enter their email') or contains(text(), 'know this person')]"
        )
        if email_prompt:
            logger.warning(f"  [Skip] Recruiter {author_name or slug} requires direct email verification to connect.")
            dismiss = driver.find_elements(By.XPATH, "//div[contains(@class, 'artdeco-modal')]//button[contains(@aria-label, 'Dismiss') or .//span[text()='Cancel']]")
            if dismiss:
                dismiss[0].click()
            return False, "email_verification_required"

        # Click 'Send without a note' to preserve monthly custom note limits
        send_without_note = driver.find_elements(
            By.XPATH,
            "//button[contains(@aria-label, 'Send without a note') or .//span[text()='Send without a note']] | "
            "//div[contains(@class, 'artdeco-modal')]//button[contains(@class, 'artdeco-button--primary') and (.//span[text()='Send'] or contains(., 'Send'))]"
        )
        if send_without_note and send_without_note[0].is_displayed():
            driver.execute_script("arguments[0].click();", send_without_note[0])
            time.sleep(random.uniform(1.5, 2.5))
    except Exception as e:
        logger.warning(f"Error handling connection modal for {author_name or slug}: {e}")

    # 5. Success Recording
    record_invitation_sent(
        slug=slug,
        name=author_name,
        headline=headline,
        profile_url=profile_url,
        context_url=context_url
    )
    record_sent_invite_csv(
        name=author_name or slug,
        profile_url=profile_url,
        context_url=context_url,
        note_sent=False
    )

    logger.info(f"  🤝 [INVITATION SENT] Connected with hiring decision-maker: {author_name or slug} (without note)!")
    time.sleep(random.uniform(5.5, 9.0))
    return True, "sent"


def auto_connect_with_hiring_author(
    driver: WebDriver,
    lead: dict,
    current_connects: int,
    max_connects: int = 10
) -> tuple[bool, str]:
    """
    Helper to auto-connect with the author of a discovered hiring post.
    Ensures daily cap is respected and updates CRM.
    """
    if current_connects >= max_connects:
        return False, "daily_cap_reached"

    profile_url = lead.get("profile_url") or lead.get("recruiter_profile_url") or ""
    author_name = lead.get("author") or "Recruiter"
    headline = lead.get("headline") or ""
    post_url = lead.get("post_url") or ""

    if not profile_url:
        return False, "no_profile_url"

    from post_engager import check_for_linkedin_restrictions
    if check_for_linkedin_restrictions(driver):
        logger.critical("🚨 LinkedIn restriction detected before opening profile for invitation. Aborting.")
        return False, "account_restricted"

    success, reason = send_connection_request(
        driver=driver,
        profile_url=profile_url,
        author_name=author_name,
        headline=headline,
        send_note=False,
        context_url=post_url
    )

    return success, reason


def connect_via_isolated_tab(
    driver: WebDriver,
    profile_url: str,
    author_name: str = "",
    headline: str = "",
    context_url: str = "",
    daily_limit: int = 25
) -> tuple[bool, str]:
    """
    Opens the recruiter profile in an isolated tab to preserve the search page state,
    dispatches the connection invitation, and closes the tab.
    """
    if not profile_url:
        return False, "no_profile_url"

    from post_engager import check_for_linkedin_restrictions
    if check_for_linkedin_restrictions(driver):
        logger.critical("🚨 LinkedIn restriction detected before opening profile for invitation. Aborting.")
        return False, "account_restricted"

    sent_today = count_invitations_sent_today()
    if sent_today >= daily_limit:
        logger.info(f"  [Daily Ceiling] Maximum daily connection invitations reached ({sent_today}/{daily_limit}). Skipping tab.")
        return False, "daily_limit_reached"

    slug = extract_clean_slug(profile_url)
    if not slug or slug in {"me", "unavailable"}:
        return False, "invalid_slug"

    if is_connected_or_invited(slug):
        logger.debug(f"  [CRM Pre-check] {author_name or slug} is already marked as CONNECTION or PENDING_INVITE. Skipping tab.")
        return False, "already_in_crm"

    if len(driver.window_handles) == 0:
        return False, "no_window"

    orig_handle = driver.current_window_handle
    success = False
    reason = "unknown"

    try:
        driver.execute_script("window.open(arguments[0], '_blank');", profile_url)
        time.sleep(random.uniform(1.5, 2.5))
        new_handles = [h for h in driver.window_handles if h != orig_handle]
        if new_handles:
            driver.switch_to.window(new_handles[-1])
            success, reason = send_connection_request(
                driver=driver,
                profile_url=profile_url,
                author_name=author_name,
                headline=headline,
                send_note=False,
                context_url=context_url
            )
            driver.close()
    except Exception as e:
        logger.warning(f"Error connecting in isolated tab for {author_name}: {e}")
        reason = str(e)
    finally:
        try:
            driver.switch_to.window(orig_handle)
        except Exception:
            if driver.window_handles:
                driver.switch_to.window(driver.window_handles[0])

    return success, reason


# ---------------------------------------------------------------------------
# 3. Dedicated Recruiter Connection Campaign (Weekly Quota Optimizer)
# ---------------------------------------------------------------------------

def get_candidates_for_connection(limit: int = 50) -> list[dict]:
    """
    Retrieves qualified recruiter and hiring manager leads from CSV and DuckDB
    who have not yet been sent a connection invitation.
    Prioritizes:
    1. Active Data Engineering recruiters from recruiter_job_leads.csv
    2. Job Hirers from network_crm.duckdb
    """
    candidates = []
    seen_slugs = set()

    # Pre-populate seen slugs with all existing sent invitations
    if os.path.isfile(SENT_INVITATIONS_CSV):
        try:
            with open(SENT_INVITATIONS_CSV, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.reader(f)
                next(reader, None)
                for row in reader:
                    if len(row) > 2 and row[2]:
                        s = extract_clean_slug(row[2])
                        if s:
                            seen_slugs.add(s)
        except Exception:
            pass

    # Source 1: recruiter_job_leads.csv
    leads_csv = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recruiter_job_leads.csv")
    if os.path.isfile(leads_csv):
        try:
            with open(leads_csv, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    url = (row.get("Recruiter Profile URL") or "").strip()
                    if not url or "/in/" not in url:
                        continue
                    slug = extract_clean_slug(url)
                    if not slug or slug in seen_slugs or slug in {"me", "unavailable"}:
                        continue
                    if is_connected_or_invited(slug):
                        seen_slugs.add(slug)
                        continue

                    name = row.get("Recruiter / Poster") or slug
                    headline = row.get("Headline") or ""
                    post_url = row.get("Post URL") or ""
                    candidates.append({
                        "slug": slug,
                        "name": name,
                        "headline": headline,
                        "profile_url": url,
                        "context_url": post_url,
                        "source": "Recruiter Post Lead"
                    })
                    seen_slugs.add(slug)
                    if len(candidates) >= limit:
                        return candidates
        except Exception as e:
            logger.debug(f"Error loading candidates from recruiter_job_leads.csv: {e}")

    # Source 2: network_crm.duckdb (JOB_HIRER and RECRUITER)
    try:
        from crm_db import get_db_connection
        con = get_db_connection()
        try:
            rows = con.execute("""
                SELECT slug, name, headline, company
                FROM people
                WHERE relationship_status IN ('JOB_HIRER', 'RECRUITER')
                ORDER BY created_at DESC
                LIMIT 150
            """).fetchall()
            for r_slug, r_name, r_head, r_comp in rows:
                if not r_slug or r_slug in seen_slugs or r_slug in {"me", "unavailable"}:
                    continue
                if is_connected_or_invited(r_slug):
                    seen_slugs.add(r_slug)
                    continue

                candidates.append({
                    "slug": r_slug,
                    "name": r_name or r_slug,
                    "headline": r_head or (f"Hiring at {r_comp}" if r_comp else ""),
                    "profile_url": f"https://www.linkedin.com/in/{r_slug}/",
                    "context_url": "",
                    "source": "Job Hirer"
                })
                seen_slugs.add(r_slug)
                if len(candidates) >= limit:
                    break
        finally:
            con.close()
    except Exception as e:
        logger.debug(f"Error loading candidates from CRM DB: {e}")

    return candidates


def run_connection_campaign(
    driver: WebDriver,
    config: dict = None,
    max_daily: int = 20,
    max_weekly: int = 120
) -> int:
    """
    Dedicated Smart Connection Campaign:
    Paces invitations across pre-qualified recruiters & job hirers to fully utilize
    the safe weekly limit (~100-140/week or 15-20/day) WITHOUT burning custom note quotas
    and without risky profile search scraping.
    """
    from post_engager import check_for_linkedin_restrictions
    if check_for_linkedin_restrictions(driver):
        logger.critical("🚨 LinkedIn restriction detected before running connection campaign. Aborting.")
        return 0

    sent_today = count_invitations_sent_today()
    sent_week = count_invitations_sent_this_week()

    logger.info("=" * 60)
    logger.info("   LINKEDIN SMART CONNECTION CAMPAIGN (WEEKLY LIMIT OPTIMIZER)")
    logger.info(f"   Invitations Sent Today: {sent_today}/{max_daily}")
    logger.info(f"   Invitations Sent Past 7 Days: {sent_week}/{max_weekly} (Rolling Weekly Target)")
    logger.info("=" * 60)

    remaining_daily = max(0, max_daily - sent_today)
    remaining_weekly = max(0, max_weekly - sent_week)
    allowed_now = min(remaining_daily, remaining_weekly)

    if allowed_now <= 0:
        if remaining_weekly <= 0:
            logger.info(f"✓ Weekly invitation budget reached ({sent_week}/{max_weekly} in rolling 7 days).")
            logger.info("  Pausing connection campaign until previous invitations age past 7 days to protect account.")
        else:
            logger.info(f"✓ Daily invitation budget reached ({sent_today}/{max_daily} today).")
            logger.info("  Pausing connection campaign until tomorrow.")
        return 0

    candidates = get_candidates_for_connection(limit=allowed_now * 2)
    if not candidates:
        logger.info("No uninvited recruiter or hirer leads found in database. Run lead mining to discover more.")
        return 0

    logger.info(f"Found {len(candidates)} qualified recruiter candidates. Dispatching up to {allowed_now} invitations...")

    total_sent = 0
    for idx, c in enumerate(candidates, 1):
        if total_sent >= allowed_now:
            break

        if check_for_linkedin_restrictions(driver):
            logger.critical("🚨 LinkedIn restriction detected mid-campaign. Halting immediately.")
            break

        name = c["name"]
        slug = c["slug"]
        url = c["profile_url"]
        headline = c["headline"][:50] if c["headline"] else ""
        source = c["source"]

        logger.info(f"\n[{total_sent + 1}/{allowed_now}] Inviting: {name} ({headline}) [{source}]")
        ok, reason = send_connection_request(
            driver=driver,
            profile_url=url,
            author_name=name,
            headline=headline,
            context_url=c.get("context_url", ""),
            daily_limit=max_daily
        )

        if ok:
            total_sent += 1
            logger.info(f"  ✓ Connected ({total_sent}/{allowed_now} this session).")
            pause = random.uniform(18.0, 35.0)
            logger.info(f"  (Human safety pause: {pause:.1f}s)")
            time.sleep(pause)
        elif reason == "weekly_limit_reached":
            logger.warning("  ⚠️ LinkedIn confirmed weekly limit reached via modal. Stopping campaign.")
            break
        elif reason in ["daily_limit_reached", "account_restricted"]:
            break

    logger.info("=" * 60)
    logger.info(f"CONNECTION CAMPAIGN COMPLETE: Sent {total_sent} invitations (Week total: {sent_week + total_sent}/{max_weekly}).")
    logger.info("=" * 60)
    return total_sent
