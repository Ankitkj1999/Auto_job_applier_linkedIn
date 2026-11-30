import re
import time
import urllib.parse
import logging
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver

logger = logging.getLogger("LinkedInBot")


GEO_ID_MAP = {
    "india": "102713980",
    "ireland": "104738515",
    "singapore": "102454443",
    "united kingdom": "102257491",
    "england": "102257491",
    "uk": "102257491",
    "united arab emirates": "104305776",
    "uae": "104305776",
    "dubai": "104305776",
}


def build_linkedin_search_url(
    keyword: str,
    location: str,
    page_num: int = 1,
    easy_apply_only: bool = True,
    sort_by_date: bool = True,
    freshness_days: int = 7,
    geo_id: str = None,
    remote_only: bool = False,
) -> str:
    """
    Builds the LinkedIn job search URL with applied filters:
    - keywords: search term
    - location: target city/country/region
    - geoId: LinkedIn Geo ID (e.g. 102713980 for India, 104738515 for Ireland, 102257491 for UK, etc.)
    - f_AL: Easy Apply filter
    - sortBy: DD for Date Posted / Most Recent
    - f_TPR: Time posted filter (r86400 = 24h, r259200 = 3 days, r604800 = 1 week)
    - f_WT: Work type (2 = Remote)
    - start: pagination offset (25 jobs per page)
    """
    params = {
        "keywords": keyword.strip(),
        "location": location.strip(),
    }

    # Automatically attach LinkedIn GeoId for India or International hubs
    loc_lower = location.strip().lower()
    if geo_id:
        params["geoId"] = str(geo_id)
    elif loc_lower in GEO_ID_MAP and GEO_ID_MAP[loc_lower]:
        params["geoId"] = GEO_ID_MAP[loc_lower]
    elif loc_lower == "india":
        params["geoId"] = "102713980"
    elif "," in loc_lower and not remote_only:
        params["distance"] = "25"

    if easy_apply_only:
        params["f_AL"] = "true"

    if sort_by_date:
        params["sortBy"] = "DD"

    if freshness_days:
        seconds = freshness_days * 86400
        params["f_TPR"] = f"r{seconds}"

    if remote_only or loc_lower in ["remote", "worldwide"]:
        params["f_WT"] = "2"
        if loc_lower in ["worldwide", "remote"]:
            params.pop("location", None)

    if page_num > 1:
        params["start"] = str((page_num - 1) * 25)

    params["origin"] = "JOB_SEARCH_PAGE_JOB_FILTER"

    query_str = urllib.parse.urlencode(params)
    return f"https://www.linkedin.com/jobs/search/?{query_str}"



def is_title_relevant(title: str, bad_words: list[str], mandatory_keywords: list[str] = None) -> bool:
    """
    Strict 2-layer title filter:
    1. Blacklist: Must NOT match any forbidden word.
    2. Whitelist: MUST contain at least one mandatory keyword.
    """
    t_low = title.lower()

    # 1. Reject forbidden terms
    for w in bad_words:
        pattern = r"(?<!\w)" + re.escape(w.lower()) + r"(?!\w)"
        if re.search(pattern, t_low):
            return False

    # 2. Require at least one mandatory keyword
    if mandatory_keywords:
        matched = any(k.lower() in t_low for k in mandatory_keywords)
        if not matched:
            return False

    return True


def parse_experience_range(exp_text: str) -> tuple[float | None, float | None]:
    """
    Parses experience strings like '3-5 Yrs', '4+ years', 'Minimum 5 years', '2 to 7 years',
    or extracts experience requirements from full job descriptions.
    Returns (min_exp, max_exp).
    """
    if not exp_text:
        return None, None

    clean = exp_text.strip().lower()

    # If it's a short isolated string like '3-5' or '3 - 6' without unit (e.g. from an exp badge)
    if len(clean) <= 15:
        m_short = re.match(r'^(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?|yoe)?$', clean)
        if m_short:
            v1, v2 = float(m_short.group(1)), float(m_short.group(2))
            if v1 <= 25 and v2 <= 25:
                return v1, v2

    # In text/descriptions: exclude company age/history patterns like 'for 20 years', '25 years ago'
    # 1. Explicit experience prefix: 'experience: 3-5 years', 'exp: 3+ yrs', etc.
    m_exp_pref = re.search(
        r'(?:experience|exp|background)(?:\s+(?:required|needed|preferred|level))?[:\s]+(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?|yoe)',
        clean
    )
    if m_exp_pref:
        v1, v2 = float(m_exp_pref.group(1)), float(m_exp_pref.group(2))
        if v1 <= 25 and v2 <= 25:
            return v1, v2

    m_exp_plus = re.search(
        r'(?:experience|exp|background)(?:\s+(?:required|needed|preferred|level))?[:\s]+(\d+(?:\.\d+)?)\s*\+\s*(?:years?|yrs?|yoe)',
        clean
    )
    if m_exp_plus:
        v1 = float(m_exp_plus.group(1))
        if v1 <= 25:
            return v1, None

    # 2. '3-5 years of experience', '3-5 yrs', '3 to 6 years'
    # Must have MANDATORY year/yr/yoe unit and NOT preceded by 'founded', 'ago', 'history of'
    range_candidates = list(re.finditer(r'(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)\s*(?:\+)?\s*(?:years?|yrs?|yoe)', clean))
    for m in range_candidates:
        start_idx = m.start()
        prefix = clean[max(0, start_idx - 30):start_idx]
        suffix = clean[m.end():min(len(clean), m.end() + 30)]
        if any(skip in prefix for skip in ['ago', 'founded', 'established', 'history of', 'for over', 'past']):
            continue
        if any(skip in suffix for skip in ['ago', 'old']):
            continue
        v1, v2 = float(m.group(1)), float(m.group(2))
        if v1 <= 25 and v2 <= 25:
            return v1, v2

    # 3. '3+ years of experience', '5+ years'
    plus_candidates = list(re.finditer(r'(\d+(?:\.\d+)?)\s*\+\s*(?:years?|yrs?|yoe)', clean))
    for m in plus_candidates:
        start_idx = m.start()
        prefix = clean[max(0, start_idx - 30):start_idx]
        suffix = clean[m.end():min(len(clean), m.end() + 30)]
        if any(skip in prefix for skip in ['ago', 'founded', 'established', 'history of', 'for over', 'past']):
            continue
        if any(skip in suffix for skip in ['ago', 'old']):
            continue
        v1 = float(m.group(1))
        if v1 <= 25:
            return v1, None

    # 4. 'minimum 3 years', 'at least 3 years'
    min_candidates = list(re.finditer(r'(?:min|minimum|at least)\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?|yoe)', clean))
    for m in min_candidates:
        v1 = float(m.group(1))
        if v1 <= 25:
            return v1, None

    # 5. Single number '3 years of experience', '3 yrs experience', or standalone '3 years' in short strings
    single_candidates = list(re.finditer(r'(\d+(?:\.\d+)?)\s*(?:years?|yrs?|yoe)(?:\s+(?:of\s+)?(?:relevant\s+|hands-on\s+|work\s+|professional\s+|industry\s+|total\s+)?(?:experience|exp))?', clean))
    for m in single_candidates:
        start_idx = m.start()
        prefix = clean[max(0, start_idx - 30):start_idx]
        suffix = clean[m.end():min(len(clean), m.end() + 30)]
        if any(skip in prefix for skip in ['ago', 'founded', 'established', 'history of', 'for over', 'past']):
            continue
        if any(skip in suffix for skip in ['ago', 'old']):
            continue
        # If it's a long description, require the word 'experience' or 'exp' nearby
        if len(clean) > 50:
            surrounding = clean[max(0, start_idx - 30):min(len(clean), m.end() + 30)]
            if not ('experience' in surrounding or 'exp' in surrounding or 'required' in surrounding or 'qualification' in surrounding):
                continue
        v1 = float(m.group(1))
        if v1 <= 25:
            return v1, v1

    return None, None


def is_experience_suitable(
    job_exp_text: str,
    candidate_exp: float = 3.5,
    min_allowed: float = 1.0,
    max_allowed: float = 6.0,
    max_stretch: float = 1.5,
) -> tuple[bool, str]:
    """
    Evaluates whether the candidate is suitable for the job's experience requirement.
    """
    min_req, max_req = parse_experience_range(job_exp_text)
    if min_req is None and max_req is None:
        return True, "No specific experience range mentioned"

    if min_req is not None:
        if min_req > (candidate_exp + max_stretch):
            return False, f"Job requires min {min_req:g} YOE (Candidate: {candidate_exp:g} YOE, max stretch: {max_stretch:g})"
        if min_req > max_allowed:
            return False, f"Job min exp {min_req:g} exceeds max threshold of {max_allowed:g} YOE"

    if max_req is not None and max_req < min_allowed:
        return False, f"Job max exp {max_req:g} is below candidate minimum threshold of {min_allowed:g} YOE"

    return True, "Experience matches candidate profile"


def scroll_jobs_list_to_load_all(driver: WebDriver, steps: int = 5):
    """
    Gradually scrolls the job search results container down in increments
    to trigger lazy-loading of all cards (up to 25) before extraction.
    """
    try:
        # 0. Check and trigger scroll on modern LinkedIn AI Search UI container
        driver.execute_script("""
            const card = document.querySelector("[componentkey*='job-card-component-ref']");
            if (card) {
                let p = card.parentElement;
                while (p && p !== document.body) {
                    if (p.scrollHeight > p.clientHeight + 50) {
                        p.scrollTop = p.scrollHeight;
                        setTimeout(() => { p.scrollTop = 0; }, 150);
                        break;
                    }
                    p = p.parentElement;
                }
            }
        """)

        container = driver.find_elements(
            By.XPATH,
            "//div[contains(@class, 'jobs-search-results-list')] | "
            "//div[contains(@class, 'scaffold-layout__list-detail')]//div[contains(@class, 'scaffold-layout__list')] | "
            "//div[contains(@class, 'scaffold-layout__list')] | "
            "//div[contains(@class, 'jobs-search-two-pane__wrapper')] | "
            "//ul[contains(@class, 'jobs-search-results-list__list')]/parent::div | "
            "//ul[contains(@class, 'jobs-search__results-list')]/parent::div"
        )
        if container and container[0].is_displayed():
            c = container[0]
            for step in range(1, steps + 1):
                fraction = step / float(steps)
                driver.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight * arguments[1];", c, fraction)
                time.sleep(0.35)
            time.sleep(0.4)
            # Smoothly scroll back to top in two steps so virtual DOM elements remain mounted
            driver.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight * 0.2;", c)
            time.sleep(0.2)
            driver.execute_script("arguments[0].scrollTop = 0;", c)
            time.sleep(0.3)
        else:
            for step in range(1, steps + 1):
                fraction = step / float(steps)
                driver.execute_script(f"window.scrollTo(0, document.body.scrollHeight * {fraction});")
                time.sleep(0.3)
            time.sleep(0.3)
            driver.execute_script("window.scrollTo(0, 0);")
            time.sleep(0.3)
    except Exception as e:
        logger.debug(f"Scroll jobs list error: {e}")


def extract_job_cards(driver: WebDriver) -> list:
    """
    Scrapes all job cards on the LinkedIn search results page.
    Simulates gentle scroll down on the jobs list panel to lazy-load all cards.
    """
    scroll_jobs_list_to_load_all(driver)
    cards = driver.find_elements(
        By.XPATH,
        "//div[contains(@componentkey, 'job-card-component-ref')] | "
        "//ul[contains(@class, 'jobs-search-results-list__list')]/li | "
        "//ul[contains(@class, 'jobs-search__results-list')]/li | "
        "//li[contains(@class, 'jobs-search-results-list__list-item')] | "
        "//li[contains(@class, 'jobs-search-results__list-item')] | "
        "//li[contains(@class, 'scaffold-layout__list-item')] | "
        "//li[@data-occludable-job-id] | "
        "//div[@data-job-id] | "
        "//div[contains(@class, 'job-card-container')]"
    )
    return cards


def extract_card_metadata(driver: WebDriver) -> list[dict]:
    """
    High-speed batch extraction of card metadata (title, company, location, URL, jobId, has_easy_apply)
    via a single JavaScript execution. Runs in ~10-20ms for the entire page, eliminating thousands
    of redundant DOM queries across non-eligible cards.
    """
    # 1. Trigger gradual lazy-load scroll to load all ~25 cards
    scroll_jobs_list_to_load_all(driver)

    js_code = r"""
    const items = Array.from(document.querySelectorAll(
        "li.jobs-search-results-list__list-item, li.jobs-search-results__list-item, li.scaffold-layout__list-item, ul.jobs-search-results-list__list > li, ul.jobs-search__results-list > li, div.job-card-container, div.job-card-job-posting-card, li[data-occludable-job-id], div[data-job-id], div[data-view-name*='job-card'], div.base-card"
    ));
    const results = [];
    const seenIds = new Set();

    for (let i = 0; i < items.length; i++) {
        const item = items[i];
        const titleLink = item.querySelector(
            "a.job-card-list__title--link, a.job-card-container__link, a.job-card-list__title, a.artdeco-entity-lockup__title, a[href*='/jobs/view/'], a[href*='currentJobId']"
        );
        if (!titleLink) continue;

        const rawTitle = (titleLink.innerText || "").split('\n')[0].trim();
        if (!rawTitle) continue;

        const href = titleLink.href || "";
        let jobId = item.getAttribute("data-job-id") || item.getAttribute("data-occludable-job-id") || "";
        if (!jobId && href) {
            const m = href.match(/view\/(\d+)/) || href.match(/currentJobId=(\d+)/);
            if (m) jobId = m[1];
        }
        if (!jobId && href) {
            jobId = href.split("?")[0];
        }
        if (!jobId || seenIds.has(jobId)) continue;
        seenIds.add(jobId);

        const compElem = item.querySelector(
            ".job-card-container__primary-description, a.job-card-container__company-name, .job-card-container__company-name, .artdeco-entity-lockup__subtitle, .job-card-container__subtitle"
        );
        const locElem = item.querySelector(
            "li.job-card-container__metadata-item, .job-card-container__metadata-wrapper span, .artdeco-entity-lockup__caption, .job-card-container__metadata-item"
        );
        const cardText = (item.innerText || "").toLowerCase();
        const hasEasyApply = cardText.includes("easy apply") || cardText.includes("apply with linkedin");

        results.push({
            index: i,
            job_id: jobId,
            title: rawTitle,
            company: compElem ? compElem.innerText.trim() : "Unknown",
            location: locElem ? locElem.innerText.trim() : "",
            job_url: href,
            has_easy_apply: hasEasyApply
        });
    }

    // Fallback: Modern LinkedIn AI-Powered Search Layout (componentkey)
    if (results.length === 0) {
        const compCards = Array.from(document.querySelectorAll("[componentkey*='job-card-component-ref']"));
        for (let i = 0; i < compCards.length; i++) {
            const card = compCards[i];
            const compKey = card.getAttribute("componentkey") || "";
            const m = compKey.match(/\d+/);
            if (!m) continue;
            const jobId = m[0];
            if (seenIds.has(jobId)) continue;
            seenIds.add(jobId);

            const text = (card.innerText || "").trim();
            const lines = text.split('\n').map(l => l.trim()).filter(Boolean);
            if (lines.length < 2) continue;

            let title = lines[0].replace(/^selected,\s*/i, "").replace(/\(verified job\)/i, "").trim();
            let company = lines[1];
            let loc = lines[2] || "";

            // If line 0 was an accessibility wrapper or duplicate
            if (lines.length >= 3 && (lines[0].includes(lines[1]) || lines[0].toLowerCase().startsWith("selected"))) {
                title = lines[1].replace(/\(verified job\)/i, "").trim();
                company = lines[2];
                loc = lines[3] || "";
            }
            const cardText = text.toLowerCase();
            const hasEasyApply = cardText.includes("easy apply") || cardText.includes("apply with linkedin");
            const jobUrl = "https://www.linkedin.com/jobs/view/" + jobId + "/";

            results.push({
                index: i,
                job_id: jobId,
                title: title,
                company: company,
                location: loc,
                job_url: jobUrl,
                has_easy_apply: hasEasyApply
            });
        }
    }
    return results;
    """
    try:
        cards_data = driver.execute_script(js_code)
        if cards_data and isinstance(cards_data, list):
            return cards_data
    except Exception as e:
        logger.debug(f"JS metadata extraction failed: {e}")

    # Fallback to standard extraction if JS fails
    fallback_cards = extract_job_cards(driver)
    results = []
    seen = set()
    for idx, card in enumerate(fallback_cards):
        try:
            title_elems = card.find_elements(
                By.XPATH,
                ".//a[contains(@class, 'job-card-list__title') or contains(@class, 'job-card-container__link') or contains(@class, 'title') or contains(@href, '/jobs/view/')] | .//strong"
            )
            if not title_elems:
                continue
            raw_title = title_elems[0].text.strip().split("\n")[0].strip()
            href = title_elems[0].get_attribute("href") or ""
            job_id = card.get_attribute("data-job-id") or card.get_attribute("data-occludable-job-id") or ""
            if not job_id and href:
                m = re.search(r'view/(\d+)', href) or re.search(r'currentJobId=(\d+)', href)
                if m:
                    job_id = m.group(1)
            if not job_id:
                job_id = href.split("?")[0]
            if not job_id or job_id in seen:
                continue
            seen.add(job_id)

            company = "Unknown"
            try:
                comp_elem = card.find_element(
                    By.XPATH,
                    ".//span[contains(@class, 'job-card-container__primary-description')] | .//a[contains(@class, 'job-card-container__company-name')] | .//div[contains(@class, 'artdeco-entity-lockup__subtitle')]"
                )
                company = comp_elem.text.strip()
            except Exception:
                pass

            location = ""
            try:
                loc_elem = card.find_element(
                    By.XPATH,
                    ".//li[contains(@class, 'job-card-container__metadata-item')] | .//span[contains(@class, 'job-card-container__metadata-wrapper')] | .//div[contains(@class, 'artdeco-entity-lockup__caption')]"
                )
                location = loc_elem.text.strip()
            except Exception:
                pass

            has_easy_apply = "easy apply" in (card.text or "").lower()

            results.append({
                "index": idx,
                "job_id": job_id,
                "title": raw_title,
                "company": company,
                "location": location,
                "job_url": href,
                "has_easy_apply": has_easy_apply
            })
        except Exception:
            continue
    return results


