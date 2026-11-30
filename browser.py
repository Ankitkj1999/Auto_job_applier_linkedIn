import os
import time
import logging
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.common.exceptions import NoSuchWindowException, WebDriverException

logger = logging.getLogger("LinkedInBot")


def get_chromedriver_path(config: dict = None) -> str:
    """Finds chromedriver from config or environment override, or returns empty to let Selenium Manager handle it."""
    # Check explicit config or environment override
    settings = (config or {}).get("settings", {})
    configured_path = settings.get("chromedriver_path") or os.environ.get("CHROMEDRIVER_PATH")
    if configured_path and os.path.isfile(configured_path) and os.access(configured_path, os.X_OK):
        return configured_path

    # Check if webdriver_manager is optionally installed
    try:
        from webdriver_manager.chrome import ChromeDriverManager
        return ChromeDriverManager().install()
    except Exception:
        pass

    # Standard system packages (e.g. chromium-chromedriver via apt)
    for p in ["/usr/bin/chromedriver", "/usr/local/bin/chromedriver"]:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p

    # Check ~/.cache/selenium for pre-cached chromedriver to avoid external delays
    try:
        selenium_cache = os.path.expanduser("~/.cache/selenium/chromedriver")
        if os.path.isdir(selenium_cache):
            import glob
            matches = sorted(glob.glob(os.path.join(selenium_cache, "**", "chromedriver"), recursive=True), reverse=True)
            for m in matches:
                if os.path.isfile(m) and os.access(m, os.X_OK):
                    return m
    except Exception:
        pass

    return ""


def init_browser(config: dict) -> WebDriver:
    """
    Initializes a Chrome browser instance with a dedicated persistent profile.
    This preserves login cookies, active sessions, and minimizes 2FA prompts.
    """
    settings = config.get("settings", {})
    profile_dir = os.path.expanduser(settings.get("chrome_profile_dir", "~/.auto-job-apply-profile"))
    os.makedirs(profile_dir, exist_ok=True)

    # Clean up stale SingletonLock from previous runs if left behind
    lock_file = os.path.join(profile_dir, "SingletonLock")
    if os.path.exists(lock_file) or os.path.islink(lock_file):
        try:
            os.unlink(lock_file)
        except Exception:
            pass

    headless = settings.get("headless", False)

    options = Options()
    options.add_argument(f"--user-data-dir={profile_dir}")
    options.add_argument("--profile-directory=Default")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-notifications")
    options.add_argument("--start-maximized")
    options.add_argument(
        "user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    options.add_argument("--disable-renderer-backgrounding")

    if headless:
        options.add_argument("--headless=new")

    logger.info(f"Initializing browser with dedicated profile at: {profile_dir}...")

    driver_path = get_chromedriver_path(config)
    driver = None
    if driver_path:
        try:
            service = Service(executable_path=driver_path)
            driver = webdriver.Chrome(service=service, options=options)
        except Exception as e:
            logger.warning(
                f"Failed to launch Chrome with driver at '{driver_path}' ({e}). "
                "Falling back to Selenium built-in manager..."
            )
            driver = webdriver.Chrome(options=options)
    else:
        # Modern Selenium automatically downloads & binds the matching ChromeDriver
        driver = webdriver.Chrome(options=options)

    driver.set_page_load_timeout(35)
    driver.set_script_timeout(35)
    driver.implicitly_wait(0)
    return driver


def safe_get(driver: WebDriver, url: str, timeout: int = 35) -> bool:
    """
    Safely navigates to a URL with timeout protection.
    If the page load exceeds the timeout, calls window.stop() to abort hanging scripts.
    """
    try:
        driver.get(url)
        return True
    except Exception as e:
        err_msg = str(e).lower()
        if "timeout" in err_msg or "timed out" in err_msg:
            logger.warning(f"Page load timed out for {url[:80]}... Aborting pending loads.")
            try:
                driver.execute_script("window.stop();")
            except Exception:
                pass
            return True
        logger.warning(f"Navigation error for {url[:80]}: {e}")
        return False


def detect_linkedin_restriction(driver: WebDriver) -> tuple[bool, str]:
    """
    Detects if LinkedIn has placed an account restriction, security checkpoint,
    CAPTCHA challenge, or Commercial Use Limit on the account.
    Returns (is_restricted: bool, reason: str).
    """
    try:
        curr_url = driver.current_url.lower()
        if any(p in curr_url for p in ["checkpoint", "security-check", "challenge", "restriction"]):
            return True, f"Security checkpoint / challenge URL detected ({curr_url})"

        page_source = driver.page_source.lower()
        if "temporarily restricted" in page_source:
            return True, "Account is temporarily restricted (LinkedIn restriction notice)"
        if "unusually high volume" in page_source or "accessed an unusually high volume" in page_source:
            return True, "LinkedIn detected unusually high volume of profile data access"
        if "restricted your account" in page_source:
            return True, "LinkedIn account restriction notice active"
        if "commercial use limit" in page_source:
            return True, "LinkedIn Commercial Use Limit on search reached"
        if "unusual activity" in page_source:
            return True, "LinkedIn unusual activity warning detected"
    except Exception:
        pass
    return False, ""


def is_linkedin_logged_in(driver: WebDriver) -> bool:
    """
    Checks whether the current browser session is actively authenticated on LinkedIn.
    """
    try:
        curr_url = driver.current_url.lower()
        if any(path in curr_url for path in ["/feed", "/jobs", "/mynetwork", "/messaging", "/notifications"]):
            return True

        # Check for global navigation elements or search bar
        nav_elements = driver.find_elements(
            By.XPATH,
            "//nav[contains(@class, 'global-nav')] | "
            "//input[contains(@class, 'search-global-typeahead__input')] | "
            "//button[contains(@class, 'global-nav__primary-link-me-menu-trigger')] | "
            "//div[contains(@class, 'feed-identity-module')]"
        )
        for elem in nav_elements:
            if elem.is_displayed():
                return True
    except Exception:
        pass
    return False


def verify_linkedin_login(driver: WebDriver) -> bool:
    """
    Verifies authentication on LinkedIn. If not logged in, opens LinkedIn
    and prompts the user to log in interactively.
    Immediately halts if an account restriction or checkpoint is detected.
    """
    try:
        driver.get("https://www.linkedin.com/feed/")
    except (NoSuchWindowException, WebDriverException) as e:
        logger.error(f"Browser window was closed or became unreachable while loading LinkedIn: {e}")
        return False

    # Immediate pre-flight check for account restriction
    restricted, reason = detect_linkedin_restriction(driver)
    if restricted:
        logger.critical("=" * 70)
        logger.critical(f"🚨 CRITICAL: LinkedIn Account is RESTRICTED or CHALLENGED! ({reason})")
        logger.critical("Aborting bot execution immediately to protect your LinkedIn account.")
        logger.critical("Please allow the restriction window to expire and do not run scrapers.")
        logger.critical("=" * 70)
        return False

    # Allow up to 12 seconds for the feed to load cookies and render UI
    for _ in range(6):
        time.sleep(2)
        try:
            restricted, reason = detect_linkedin_restriction(driver)
            if restricted:
                logger.critical(f"🚨 CRITICAL: LinkedIn Account RESTRICTION detected: {reason}")
                return False
            if is_linkedin_logged_in(driver):
                logger.info("✓ Already logged in to LinkedIn!")
                return True
        except (NoSuchWindowException, WebDriverException):
            logger.error("Browser window was closed while verifying login.")
            return False

    logger.warning("=" * 60)
    logger.warning("⚠️ NOT LOGGED IN TO LINKEDIN")
    logger.warning("Please log in to LinkedIn in the opened Chrome window.")
    logger.warning("Waiting for login to complete (checking every 5 seconds)...")
    logger.warning("=" * 60)

    try:
        driver.get("https://www.linkedin.com/login")
        for _ in range(36):  # Wait up to 3 minutes
            time.sleep(5)
            restricted, reason = detect_linkedin_restriction(driver)
            if restricted:
                logger.critical(f"🚨 CRITICAL: LinkedIn Account RESTRICTION detected during login: {reason}")
                return False
            if is_linkedin_logged_in(driver):
                logger.info("✓ LinkedIn login detected successfully!")
                return True
    except (NoSuchWindowException, WebDriverException) as e:
        logger.error(f"Browser window closed or became unreachable during interactive login: {e}")
        return False

    logger.error("Timed out waiting for LinkedIn login. Please run the bot again.")
    return False
    return False


def safe_quit_browser(driver: WebDriver, timeout_sec: float = 4.0):
    """Safely quits Selenium WebDriver without hanging on lingering browser threads."""
    if not driver:
        return
    import threading
    t = threading.Thread(target=driver.quit)
    t.daemon = True
    t.start()
    t.join(timeout=timeout_sec)
