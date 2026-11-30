import os
import sys
import json
import argparse
import logging
from browser import init_browser, verify_linkedin_login
from job_applier import apply_to_linkedin_jobs
from post_engager import engage_with_hiring_posts
from tech_post_engager import engage_with_tech_posts
from recruiter_lead_miner import mine_recruiter_job_leads
from invitation_manager import withdraw_stale_invitations
from network_crm_touch import run_crm_network_touch
from crm_db import get_crm_stats
from system_inhibitor import SleepInhibitor

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "linkedin_bot.log")
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
LOCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".bot.lock")

logger = logging.getLogger("LinkedInBot")


def print_crm_stats():
    """Outputs a formatted report of the master LinkedIn CRM stored in DuckDB."""
    stats = get_crm_stats()
    print("\n" + "=" * 60)
    print("             MASTER LINKEDIN NETWORK CRM (DUCKDB)")
    print("=" * 60)
    print(f" Total People in CRM:          {stats['total_people']:,}")
    print(f" Profiles Touched (Lifetime):  {stats['total_visited']:,}")
    print(f" Profiles Touched (Last 14d):  {stats['visited_last_14d']:,}")
    print("\n Network Priority Breakdown:")
    for cat, cnt in stats['categories'].items():
        print(f"   • {cat:<24} : {cnt:,}")
    print("\n Relationship Breakdown:")
    for rel, cnt in stats['relationships'].items():
        print(f"   • {rel:<24} : {cnt:,}")
    print("=" * 60 + "\n")


def is_bot_process_running(pid: int) -> bool:
    """Checks if a bot process with given PID is genuinely alive and running (not stopped/defunct/reused)."""
    if pid == os.getpid():
        return True

    try:
        os.kill(pid, 0)
    except OSError:
        return False

    cmdline_path = f"/proc/{pid}/cmdline"
    status_path = f"/proc/{pid}/status"

    if os.path.exists(cmdline_path):
        try:
            with open(cmdline_path, "rb") as f:
                cmd = f.read().decode("utf-8", errors="ignore")
            # If PID was recycled by the OS for an unrelated program, lock is stale
            if "main.py" not in cmd and "runAiBot" not in cmd and "python" not in cmd:
                return False
        except Exception:
            pass

    if os.path.exists(status_path):
        try:
            with open(status_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("State:"):
                        state = line.split(":")[1].strip()
                        # 'T' is stopped/suspended (e.g. via Ctrl+Z), 'Z' is zombie/defunct
                        if "T" in state or "Z" in state:
                            logger.warning(
                                f"Previous bot process (PID {pid}) was suspended/stopped in background (State: {state}). "
                                "Terminating stale process and overriding lock."
                            )
                            try:
                                import signal
                                os.kill(pid, signal.SIGKILL)
                            except Exception:
                                pass
                            return False
                        break
        except Exception:
            pass

    return True


def acquire_lock() -> bool:
    """Acquires a PID lock file to prevent concurrent bot processes colliding on the Chrome profile."""
    if os.path.exists(LOCK_FILE):
        try:
            with open(LOCK_FILE, "r") as f:
                pid = int(f.read().strip())
            if pid != os.getpid() and is_bot_process_running(pid):
                return False
        except (OSError, ValueError):
            pass  # Process not running, stale lock file
    try:
        with open(LOCK_FILE, "w") as f:
            f.write(str(os.getpid()))
        import atexit
        atexit.register(release_lock)
        return True
    except Exception:
        return True


def release_lock():
    """Removes the process lock file upon exit."""
    try:
        if os.path.exists(LOCK_FILE):
            try:
                with open(LOCK_FILE, "r") as f:
                    pid = int(f.read().strip())
                if pid == os.getpid():
                    os.remove(LOCK_FILE)
            except Exception:
                os.remove(LOCK_FILE)
    except Exception:
        pass


def setup_logger():
    """Sets up dual file and console logging."""
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Console Handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(formatter)
    logger.addHandler(ch)

    # File Handler
    fh = logging.FileHandler(LOG_FILE, mode="a", encoding="utf-8")
    fh.setLevel(logging.INFO)
    fh.setFormatter(formatter)
    logger.addHandler(fh)

    logger.propagate = False
    return logger


def load_config() -> dict:
    """Loads configuration from config.json."""
    if not os.path.isfile(CONFIG_FILE):
        raise FileNotFoundError(
            f"Configuration file not found at: {CONFIG_FILE}. "
            "Run './start.sh' to set up or copy 'config.example.json' to 'config.json'."
        )
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(description="LinkedIn Auto-Applier & Engagement Suite")
    parser.add_argument(
        "--mode",
        choices=["apply", "engage-posts", "tech-comment", "send-invites", "connect-leads", "lead-miner", "recruiter-leads", "withdraw-invites", "clean-invites", "crm-touch", "crm-stats", "insights", "skills", "dashboard", "query", "all", "visit-profiles", "grow-network"],
        default="apply",
        help="Operation mode: 'apply' (Job Applier), 'engage-posts' (Post Likes), 'tech-comment' (Tech Comments), 'send-invites' (Smart Recruiter Connection Campaign to Maximize Weekly Limit), 'lead-miner' (Mine Recruiter Emails & Phones), 'withdraw-invites' (Auto-Withdraw Stale Invites), 'crm-touch' (Safe Zero-Search CRM Touch), 'crm-stats' (DuckDB Metrics), 'insights' (Cross-Platform Career & Skill Intelligence), or 'all'"
    )
    parser.add_argument("--headless", action="store_true", help="Run Chrome in headless mode")
    parser.add_argument("--max-apps", type=int, default=None, help="Override maximum applications for this run")
    parser.add_argument("--max-likes", type=int, default=None, help="Override maximum post likes for this run")
    parser.add_argument("--max-comments", type=int, default=None, help="Override maximum tech comments (default: 3, max: 5)")
    parser.add_argument("--max-leads", type=int, default=None, help="Override maximum recruiter leads to mine (0 for unlimited)")
    parser.add_argument("--max-pages", type=int, default=None, help="Override maximum search pages per query for lead miner")
    parser.add_argument("--category", type=str, default=None, help="Filter lead miner by job category (e.g. 'data engineering', 'data analyst', 'sde')")
    parser.add_argument("--auto-connect", dest="auto_connect", action="store_true", default=None, help="Auto-connect with hiring post authors (send without note)")
    parser.add_argument("--no-auto-connect", dest="auto_connect", action="store_false", help="Disable auto-connect with hiring post authors")
    parser.add_argument("--max-connects", type=int, default=10, help="Maximum daily connection requests to send (default: 10)")
    parser.add_argument("--withdraw-stale", action="store_true", help="Auto-withdraw invitations older than threshold (default: 21 days)")
    parser.add_argument("--no-withdraw", action="store_true", help="Disable pre-flight automatic invitation hygiene")
    parser.add_argument("--withdraw-days", type=int, default=21, help="Threshold in days for withdrawing stale invitations (default: 21)")
    parser.add_argument("--max-withdraw", type=int, default=150, help="Maximum stale invitations to withdraw per session (default: 15)")
    parser.add_argument("--preview", action="store_true", help="Preview mode for tech comments (no actual comments posted)")
    parser.add_argument("--live", action="store_true", help="Live mode to actually post tech comments to LinkedIn")
    parser.add_argument("--max-visits", type=int, default=None, help="Override maximum profile visits for this run")
    parser.add_argument("--cadence-days", type=int, default=14, help="Touch cadence interval in days (default: 14)")
    parser.add_argument("--freshness", choices=["past-24h", "past-week", "past-month", "all"], default=None, help="Freshness filter for post search ('past-24h', 'past-week', 'past-month', or 'all')")
    parser.add_argument("--sort-by", choices=["relevance", "date_posted"], default=None, help="Sort mode for post search ('relevance' or 'date_posted')")
    parser.add_argument("--min-reactions", type=int, default=None, help="Minimum reactions threshold for tech posts")
    args = parser.parse_args()

    # Instant DuckDB stats without launching browser
    if args.mode in ("insights", "skills", "dashboard", "query"):
        from query_insights import InsightsQueryCLI
        cli = InsightsQueryCLI()
        if args.mode == "dashboard":
            from insights_generator import generate_insights_html
            p = generate_insights_html()
            print(f"✓ Interactive Dashboard ready: {p}")
        elif args.mode == "skills":
            cli.print_skills()
        else:
            cli.print_summary()
            cli.print_skills(top_n=15)
        return

    if args.mode == "crm-stats":
        print_crm_stats()
        return

    logger = setup_logger()
    logger.info("==================================================")
    logger.info(f"   LINKEDIN BOT SUITE STARTING (Mode: {args.mode})")
    logger.info("==================================================")

    if not acquire_lock():
        logger.warning("Another instance of LinkedIn Bot is currently running. Exiting to prevent browser profile collision.")
        return

    config = load_config()

    if args.headless:
        config.setdefault("settings", {})["headless"] = True
    if args.max_apps is not None:
        config.setdefault("search", {})["max_applications_per_run"] = args.max_apps
    if args.freshness:
        config.setdefault("engagement", {})["freshness"] = args.freshness

    driver = None
    with SleepInhibitor(reason=f"LinkedIn Automation Bot (Mode: {args.mode})"):
        try:
            driver = init_browser(config)
            logged_in = verify_linkedin_login(driver)
            if not logged_in:
                logger.error("Could not verify LinkedIn login. Halting execution.")
                return

            # Pre-flight invitation withdrawal if explicitly flagged
            if args.withdraw_stale:
                withdraw_stale_invitations(
                    driver,
                    max_withdraw=args.max_withdraw or 15,
                    older_than_days=args.withdraw_days or 21
                )

            if args.mode == "apply":
                apply_to_linkedin_jobs(driver, config)

            elif args.mode == "engage-posts":
                engage_with_hiring_posts(driver, config, max_likes_override=args.max_likes)

            elif args.mode == "tech-comment":
                if args.live:
                    preview_mode = False
                elif args.preview:
                    preview_mode = True
                else:
                    preview_mode = config.get("tech_engagement", {}).get("preview_mode", False)
                engage_with_tech_posts(
                    driver,
                    config,
                    max_comments_override=args.max_comments,
                    preview_override=preview_mode,
                    min_reactions_override=args.min_reactions,
                    sort_by_override=args.sort_by
                )

            elif args.mode in ["withdraw-invites", "clean-invites"]:
                withdraw_stale_invitations(
                    driver,
                    max_withdraw=args.max_withdraw or 15,
                    older_than_days=args.withdraw_days or 21
                )

            elif args.mode in ["send-invites", "connect-leads"]:
                from invitation_manager import run_connection_campaign
                run_connection_campaign(
                    driver,
                    config,
                    max_daily=args.max_connects or 20,
                    max_weekly=120
                )

            elif args.mode in ["lead-miner", "recruiter-leads"]:
                mine_recruiter_job_leads(
                    driver,
                    config,
                    max_leads_override=args.max_leads,
                    max_pages_override=args.max_pages,
                    freshness_override=args.freshness,
                    sort_by_override=args.sort_by,
                    category_filter=args.category,
                    auto_connect=args.auto_connect,
                    max_connects_override=args.max_connects,
                    auto_withdraw_stale=not args.no_withdraw,
                    withdraw_days_override=args.withdraw_days
                )

            elif args.mode in ["crm-touch", "visit-profiles", "grow-network"]:
                if args.mode in ["visit-profiles", "grow-network"]:
                    logger.warning(
                        f"⚠️ Legacy mode '{args.mode}' is deprecated for account safety to eliminate risky search patterns. "
                        f"Redirecting to 'crm-touch' (zero-search safe touchpoint for existing connections & pending invites)..."
                    )
                run_crm_network_touch(
                    driver,
                    config,
                    max_profiles=args.max_visits or 40,
                    days_interval=args.cadence_days
                )

            elif args.mode == "all":
                logger.info("Executing unified safe suite: Apply -> Post Likes -> Tech Comments -> Lead Miner -> CRM Touch...")
                apply_to_linkedin_jobs(driver, config)
                engage_with_hiring_posts(driver, config, max_likes_override=args.max_likes)
                if config.get("tech_engagement", {}).get("enabled", False):
                    if args.live:
                        preview_mode = False
                    elif args.preview:
                        preview_mode = True
                    else:
                        preview_mode = config.get("tech_engagement", {}).get("preview_mode", False)
                    engage_with_tech_posts(
                        driver,
                        config,
                        max_comments_override=args.max_comments,
                        preview_override=preview_mode
                    )
                if config.get("recruiter_lead_miner", {}).get("enabled", True):
                    mine_recruiter_job_leads(
                        driver,
                        config,
                        max_leads_override=args.max_leads,
                        max_pages_override=args.max_pages or 2,
                        freshness_override=args.freshness,
                        sort_by_override=args.sort_by,
                        category_filter=args.category or config.get("recruiter_lead_miner", {}).get("default_category"),
                        auto_connect=args.auto_connect,
                        max_connects_override=args.max_connects or 10,
                        auto_withdraw_stale=not args.no_withdraw and args.withdraw_stale,
                        withdraw_days_override=args.withdraw_days
                    )
                run_crm_network_touch(
                    driver,
                    config,
                    max_profiles=args.max_visits or 30,
                    days_interval=args.cadence_days
                )

        except KeyboardInterrupt:
            logger.warning("\nApplication paused by user (KeyboardInterrupt). Exiting cleanly...")
            sys.exit(130)
        except Exception as e:
            logger.error(f"Unexpected error during run: {e}", exc_info=True)
            sys.exit(1)
        finally:
            if driver:
                logger.info("Closing browser session...")
                try:
                    from browser import safe_quit_browser
                    safe_quit_browser(driver, timeout_sec=4.0)
                except Exception:
                    pass
            release_lock()
            logger.info("Done!")


if __name__ == "__main__":
    main()
