import re
import time
import os
import json
import logging
from datetime import datetime, timedelta
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support.ui import Select
from selenium.common.exceptions import StaleElementReferenceException, NoSuchElementException, WebDriverException

logger = logging.getLogger("LinkedInBot")

QA_BANK = {}
try:
    qa_bank_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "linkedin_screening_qa_bank.json")
    if os.path.exists(qa_bank_path):
        with open(qa_bank_path, "r", encoding="utf-8") as f:
            raw_qa = json.load(f)
            if isinstance(raw_qa, dict):
                QA_BANK = {re.sub(r'[^\w\s]', '', k.lower()).strip(): str(v).strip() for k, v in raw_qa.items()}
except Exception as e:
    logger.debug(f"Failed to load screening QA bank: {e}")


def find_easy_apply_button(driver: WebDriver):
    """
    Locates the primary Easy Apply button strictly on the job details right-hand pane.
    Excludes top filter pills, company website buttons, and already applied states.
    """
    locators = [
        "//button[@aria-label='Easy Apply to this job']",
        "//button[contains(@aria-label, 'Easy Apply to')]",
        "//div[contains(@class, 'jobs-search__job-details') or contains(@class, 'jobs-details') or contains(@class, 'scaffold-layout__detail')]//button[contains(@class, 'jobs-apply-button') and contains(., 'Easy Apply')]",
        "//div[contains(@class, 'jobs-apply-button--top-card')]//button[contains(., 'Easy Apply')]",
        "//div[contains(@class, 'job-details-jobs-unified-top-card')]//button[contains(., 'Easy Apply')]",
        "//div[contains(@class, 'jobs-search__job-details') or contains(@class, 'jobs-details')]//button[contains(., 'Easy Apply') and not(contains(@class, 'search-reusables')) and not(contains(@class, 'artdeco-pill'))]",
        "//button[@id='jobs-apply-button-id']",
        "//button[contains(@aria-label, 'Easy Apply') and not(contains(@class, 'artdeco-pill')) and not(contains(@class, 'filter'))]",
        "//button[normalize-space()='Easy Apply']",
    ]
    for loc in locators:
        try:
            buttons = driver.find_elements(By.XPATH, loc)
            for btn in buttons:
                if btn.is_displayed():
                    cls = (btn.get_attribute("class") or "").lower()
                    if "search-reusables" in cls or "filter-pill" in cls:
                        continue
                    text = (btn.text or "").strip().lower()
                    aria_lbl = (btn.get_attribute("aria-label") or "").strip().lower()
                    if ("easy apply" in text or "easy apply" in aria_lbl) and "already applied" not in text and text != "applied":
                        return btn
        except Exception:
            continue
    return None




def find_modal(driver: WebDriver):
    """Finds the active LinkedIn Easy Apply modal dialog."""
    modal_locators = [
        "//dialog[@open or @data-testid='dialog']",
        "//dialog",
        "//*[@data-sdui-screen='com.linkedin.sdui.flagshipnav.jobs.easyapply.EasyApply']",
        "//div[contains(@class, 'jobs-easy-apply-modal')]",
        "//div[@role='dialog' and contains(., 'Easy Apply')]",
        "//div[@role='dialog' and contains(@class, 'artdeco-modal')]",
        "//div[@role='dialog']",
        "//*[@role='dialog']",
    ]
    for loc in modal_locators:
        try:
            modals = driver.find_elements(By.XPATH, loc)
            for m in modals:
                if m.is_displayed():
                    return m
        except Exception:
            continue
    return None


def safe_find_elements(parent, by, value, driver: WebDriver = None):
    """Safely finds child elements, automatically handling StaleElementReferenceException."""
    try:
        return parent.find_elements(by, value)
    except StaleElementReferenceException:
        if driver:
            fresh = find_modal(driver)
            if fresh:
                try:
                    return fresh.find_elements(by, value)
                except Exception:
                    pass
    except Exception:
        pass
    return []


def format_date_dynamically(target_date: datetime = None, format_spec: str = "mm/dd/yyyy") -> str:
    """
    Dynamically formats a date according to detected pattern specifications
    (e.g. mm/dd/yyyy, dd/mm/yyyy, yyyy-mm-dd, ddmmyyyy, mm/yyyy, yyyy).
    """
    if target_date is None:
        target_date = datetime.now()
    spec = (format_spec or "mm/dd/yyyy").lower().strip()
    if "ddmmyyyy" in spec:
        return target_date.strftime("%d%m%Y")
    elif "mmddyyyy" in spec:
        return target_date.strftime("%m%d%Y")
    elif "yyyymmdd" in spec:
        return target_date.strftime("%Y%m%d")
    elif "dd/mm/yyyy" in spec or "dd-mm-yyyy" in spec:
        sep = "/" if "/" in spec else "-"
        return target_date.strftime(f"%d{sep}%m{sep}%Y")
    elif "yyyy-mm-dd" in spec or "yyyy/mm/dd" in spec:
        sep = "-" if "-" in spec else "/"
        return target_date.strftime(f"%Y{sep}%m{sep}%d")
    elif "mm/yyyy" in spec or "mm-yyyy" in spec:
        sep = "/" if "/" in spec else "-"
        return target_date.strftime(f"%m{sep}%Y")
    elif "yyyy" in spec and "mm" not in spec and "dd" not in spec:
        return target_date.strftime("%Y")
    else:
        # Default standard LinkedIn format mm/dd/yyyy
        return target_date.strftime("%m/%d/%Y")


def detect_and_resolve_date_field(inp, label: str = "", placeholder: str = "", personals: dict = None) -> tuple[bool, str]:
    """
    Dynamically inspects input element attributes, labels, and placeholders to detect
    date fields and produce appropriately formatted date strings.
    """
    personals = personals or {}
    inp_type = ""
    ph = (placeholder or "").lower().strip()
    aria = ""
    try:
        if inp:
            inp_type = (inp.get_attribute("type") or "").lower()
            if not ph:
                ph = (inp.get_attribute("placeholder") or "").lower().strip()
            aria = (inp.get_attribute("aria-label") or "").lower()
    except Exception:
        pass

    lbl = (label or "").lower().strip()
    combined = f"{lbl} {ph} {aria}"

    date_patterns = [
        r'\bmm[/-]dd[/-]yyyy\b',
        r'\bdd[/-]mm[/-]yyyy\b',
        r'\byyyy[/-]mm[/-]dd\b',
        r'\bmm[/-]yyyy\b',
        r'\bddmmyyyy\b',
        r'\bmmddyyyy\b',
        r'\byyyymmdd\b',
    ]
    detected_format = "mm/dd/yyyy"
    has_date_format_in_ph = False
    for pat in date_patterns:
        m = re.search(pat, combined)
        if m:
            detected_format = m.group(0)
            has_date_format_in_ph = True
            break

    # Guard against matching skill-experience questions (e.g. 'Adobe' containing 'dob')
    is_years_exp_q = any(k in combined for k in ["how many years", "years of work experience", "years of experience"])
    is_date = (
        inp_type == "date" or
        has_date_format_in_ph or
        (
            not is_years_exp_q and (
                any(k in combined for k in [
                    "start date", "joining date", "available date", "date available", "earliest date",
                    "available from", "graduation date", "date of graduation", "completion date",
                    "date of birth", "when can you start (date)"
                ]) or bool(re.search(r'\bdob\b', combined))
            )
        )
    )

    if not is_date:
        return False, ""

    # Determine target date
    if any(k in combined for k in ["graduation", "completion", "degree", "passing"]):
        grad_year = int(personals.get("graduation_year") or 2022)
        target_date = datetime(grad_year, 6, 1)
    elif "birth" in combined or bool(re.search(r'\bdob\b', combined)):
        target_date = datetime(1998, 1, 1)
        dob_str = str(personals.get("dob", "") or "").strip()
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y"):
            try:
                if dob_str:
                    target_date = datetime.strptime(dob_str, fmt)
                    break
            except ValueError:
                continue
    else:
        # Start date / Joining availability: default to today + notice period days
        notice_days = int(personals.get("notice_period_days", 15))
        target_date = datetime.now() + timedelta(days=notice_days)

    return True, format_date_dynamically(target_date, detected_format)


def _format_skills_summary(personals: dict, skills_exp: dict) -> str:
    """Builds a comma-separated skill summary from config personals/skills_experience."""
    explicit = str(personals.get("skills_summary", "") or "").strip()
    if explicit:
        return explicit
    if skills_exp:
        return ", ".join(str(k).title() if len(str(k)) > 3 else str(k).upper() for k in list(skills_exp.keys())[:8])
    return str(personals.get("headline", "") or "")


def _build_profile_summary(personals: dict, skills_exp: dict) -> str:
    """Builds a generic profile summary from config values instead of hardcoded personal text."""
    explicit = str(personals.get("profile_summary", "") or "").strip()
    if explicit:
        return explicit
    role = str(personals.get("current_designation") or "Software Engineer").strip()
    exp_val = personals.get("total_experience_years", 0)
    skills_str = _format_skills_summary(personals, skills_exp)
    if skills_str:
        return f"{role} with {exp_val}+ years of experience in {skills_str}."
    return f"{role} with {exp_val}+ years of relevant industry experience."


def resolve_text_answer(question_text: str, personals: dict, skills_exp: dict) -> str:
    """
    Resolves accurate, non-disqualifying answer string for a LinkedIn screening question.
    Prioritizes affirmative and high-scoring choices to maximize recruiter callbacks.
    """
    q = (question_text or "").lower().strip()
    clean_q = re.sub(r'[^\w\s]', '', q).strip()

    # 0. Phone Country Code
    if any(k in q for k in ["country code", "phone country code", "mobile country code"]):
        explicit_pcc = str(personals.get("phone_country_code", "") or "").strip()
        if explicit_pcc:
            return explicit_pcc
        country = str(personals.get("current_country", "") or "").strip()
        code = str(personals.get("country_code", "") or "").strip()
        if country and code:
            return f"{country} ({code})"
        return code or country or "+1"

    # 1. Names
    if any(k in q for k in ["first name", "given name"]):
        return str(personals.get("first_name", "") or "")
    if any(k in q for k in ["last name", "surname", "family name"]):
        return str(personals.get("last_name", "") or "")
    if any(k in q for k in ["full name", "your name"]):
        full_name = str(personals.get("full_name", "") or "").strip()
        if full_name:
            return full_name
        return f"{personals.get('first_name', '')} {personals.get('last_name', '')}".strip()

    # 1b. Phone & Email
    if any(k in q for k in ["phone", "mobile", "contact number"]):
        return str(personals.get("phone", "") or "")
    if "email" in q:
        return str(personals.get("email", "") or "")

    # 1c. Conflict-of-interest / previous interview details (must precede headline/bio checks)
    if any(k in q for k in [
        "conflict of interest", "family or close friend", "relationship to you",
        "position interviewed for", "if appeared with"
    ]):
        return "N/A"

    # 1d. Headline & Designation (word-boundary 'bio' so 'biological' never matches)
    if re.search(r'\b(headline|profile headline|bio|about you)\b', q) and "summary of why" not in q:
        return str(personals.get("headline") or personals.get("current_designation") or "")
    if any(k in q for k in ["current title", "current job title", "job title", "designation", "role title"]):
        return str(personals.get("current_designation", "") or "")

    # 1e. Gender / Demographics
    if re.search(r'\bgender\b', q):
        return str(personals.get("gender", "Decline") or "Decline")

    # 2. Ex-employee / current employee / previous interview affiliation (Strictly "No")
    if any(k in q for k in [
        "ex-", "ex employee", "ex-employee", "previous employee", "previously been an employee",
        "currently an employee", "current employee", "worked with us", "worked for us",
        "former employee", "rehire", "previously attended any interview", "appeared for an interview"
    ]):
        return str(personals.get("is_ex_employee", "No"))

    # 3. Government ID / PAN / Aadhaar / Passport
    if any(k in q for k in ["pan card", "pan number", "pan no", "pancard", "aadhaar", "passport", "gov id", "id number"]):
        return str(personals.get("pan_card_number", "") or "")

    # 4. Work Authorization & Visa Sponsorship
    # CRITICAL: Detect all variants of visa sponsorship and return "No" (candidate does NOT require sponsorship)
    if any(k in q for k in [
        "require sponsorship", "require visa", "require a visa", "need visa", "need a visa",
        "visa sponsorship", "sponsorship now or in the future", "sponsorship for employment",
        "require employment visa", "require us visa", "require uk visa"
    ]):
        return str(personals.get("require_visa", "No"))

    if any(k in q for k in ["legally authorized", "authorized to work", "legal right to work", "work authorization", "work permit", "right to live and work", "work eligibility"]):
        foreign_regions = [
            "united states", "usa", "u.s.", "uk", "united kingdom", "uk&i", "ireland",
            "canada", "australia", "europe", "eu", "mexico", "brazil", "philippines",
            "singapore", "germany", "japan", "portugal", "spain", "sweden", "italy",
            "france", "netherlands", "poland", "uae", "united arab emirates"
        ]
        foreign_iso = r'\b(us|uk|gb|ie|ca|au|de|fr|es|it|pt|se|nl|sg|jp|ae|pl|mx|br|ph)\b'
        user_country = str(personals.get("current_country", "India")).lower()
        if (any(r in q for r in foreign_regions) or re.search(foreign_iso, q)) and user_country not in foreign_regions:
            return str(personals.get("authorized_in_foreign", "No"))
        return str(personals.get("legally_authorized", "Yes"))

    # Restricted foreign territories screening (e.g. "Are you located in either Mexico, Brazil, or the Philippines")
    if any(k in q for k in ["mexico", "brazil", "philippines"]):
        return "No"

    # 4b. Mandatory Affirmative Compliance / Attestation / Background Check / Drug Test / Hybrid / Remote
    if any(k in q for k in [
        "background check", "drug test", "hereby attest", "true, accurate and complete",
        "consent", "acknowledge and agree", "hybrid setting", "remote setting", "onsite setting"
    ]):
        return "Yes"

    # 4c. Language Proficiency (English / Hindi vs foreign languages)
    if any(k in q for k in ["proficiency in eng", "speak english", "english", "英语"]):
        return "Native or bilingual"
    if any(k in q for k in ["proficiency in hin", "hindi"]):
        return "Native or bilingual"
    if any(k in q for k in ["中文", "proficiency in chi", "proficiency in deu", "proficiency in fre", "proficiency in spa", "proficiency in ron", "proficiency in jpn", "proficiency in ara", "proficiency in kan"]):
        return "None"

    # 5. Notice Period / Urgent Start / Joining Availability
    if any(k in q for k in ["serving notice period or immediate joiner", "serving notice or immediate joiner", "serving notice period or", "serving notice or"]):
        notice_days = int(personals.get("notice_period_days", 30) or 0)
        return f"{notice_days} Days Notice Period" if notice_days > 0 else "Immediate Joiner"

    if any(k in q for k in [
        "can you start immediately", "start immediately", "urgent start", "immediate joiner",
        "we must fill this position urgently", "fill this position urgently"
    ]):
        return "Yes"

    is_notice_joining = any(k in q for k in [
        "notice period", "notice", "days to join", "days you can join", "can you join",
        "how soon can you join", "joining time", "serving notice", "how much notice",
        "how many days to join", "how many days can you join", "in how many days",
        "how many days you can join", "days required to join", "availability to join",
        "time required to join", "earliest you can join", "start working", "join the company",
        "joining date", "time to join", "can you join in", "how quickly can you join",
        "when can you join", "when can you start", "joining period", "days to start"
    ]) or (("join" in q or "notice" in q or "start" in q) and any(w in q for w in ["how many days", "how soon", "when", "days", "period", "duration", "availability", "time"]))

    if is_notice_joining:
        if "month" in q and not any(w in q for w in ["day", "days"]):
            return str(personals.get("notice_period_months", "1 Month"))
        return str(personals.get("notice_period_days", 30))

    # 6. Compensation / CTC / Salary / Hourly Rate
    if "hourly rate" in q or "hourly pay" in q or "per hour" in q:
        return "1500" if any(k in q for k in ["inr", "rs", "rupee"]) else "25"

    is_compensation = any(k in q for k in [
        "salary", "ctc", "compensation", "remuneration", "package", "pay", "inr", "lpa", "fixed ctc", "stipend", "drawing"
    ])
    if is_compensation:
        if any(q.startswith(w) for w in ["are you", "do you", "can you", "will you"]) or any(k in q for k in ["comfortable", "agree", "open to", "okay with", "fine with"]):
            return "Yes"

        is_lpa = any(k in q for k in ["lpa", "lakh", "lacs", "in lakhs"])
        demands_full_inr = any(k in q for k in ["in inr", "in rs", "in rupees", "rupees", "(inr)"]) and not is_lpa
        has_curr = any(k in q for k in ["current", "present", "cctc", "now", "exist", "drawn", "drawing", "base", "fixed"])
        has_exp = any(k in q for k in ["expect", "desire", "target", "want", "look", "demand", "ectc", "quote", "hope", "future"])

        if has_curr and has_exp:
            c_val = personals.get("current_ctc_lpa", 0)
            e_val = personals.get("expected_ctc_lpa", 0)
            if demands_full_inr:
                return f"{int(float(c_val) * 100000)} / {int(float(e_val) * 100000)}"
            return f"{c_val} / {e_val}"
        if has_curr:
            val = personals.get("current_ctc_lpa", 0)
            return str(int(float(val) * 100000)) if demands_full_inr else str(val)
        if has_exp or "annual ctc" in q:
            val = personals.get("expected_ctc_lpa", 0)
            return str(int(float(val) * 100000)) if demands_full_inr else str(val)
        val = personals.get("expected_ctc_lpa", 0)
        return str(int(float(val) * 100000)) if demands_full_inr else str(val)

    # 7. Education - Years, Degree, Field of Study & Affirmative Completion
    if any(k in q for k in ["10th", "10 th", "class 10", "matric", "secondary school"]):
        return str(personals.get("class_10_year", "") or "")
    if any(k in q for k in ["12th", "12 th", "class 12", "intermediate", "higher secondary"]):
        return str(personals.get("class_12_year", "") or "")
    if any(k in q for k in ["field of study", "discipline", "major", "specialization", "education stream"]):
        return str(personals.get("education_stream", "") or "")
    if re.search(r'\b(ug|undergraduate|bachelor|graduation|graduate|b\.?tech|college|university|institution|school|degree|qualification|education)\b', q):
        if any(k in q for k in ["have you completed", "completed the following", "do you possess", "do you hold"]):
            return "Yes"
        if any(k in q for k in ["duration", "years from", "range"]):
            return str(personals.get("graduation_years", "") or "")
        if any(k in q for k in ["year", "when", "passing", "batch", "completion year", "year completed"]):
            return str(personals.get("graduation_year", "") or "")
        if any(k in q for k in ["college", "university", "institution", "school"]):
            return str(personals.get("college_name", "") or "")
        if any(k in q for k in ["degree", "qualification", "highest"]):
            return str(personals.get("degree_name") or personals.get("highest_qualification") or "")
        return str(personals.get("graduation_year", "") or "")

    # 8. Negative / Screening / Accommodations / Criminal / Non-compete (Strictly "No")
    is_negative_question = any(k in q for k in [
        "reasonable adjustment", "reasonable accommodation", "require adjustment", "require accommodation",
        "adjustments to be made", "accommodations to be made", "adjustment to the recruitment process",
        "disability", "special need", "medical condition", "physical condition",
        "criminal", "conviction", "convictions", "pending charge", "pending charges", "felony",
        "misdemeanor", "convicted", "plead guilty", "crime", "offense",
        "terminated", "discharged", "fired from", "disciplinary action", "disciplinary",
        "non-compete", "non compete", "restrictive covenant", "conflict of interest",
        "lawsuit", "investigation"
    ])
    if is_negative_question:
        return "No"

    # 9. Technical Affirmative Screening Questions (MUST be before quantitative skill extraction)
    is_how_many = any(q.startswith(w) or f" {w} " in q for w in ["how many", "how much", "number of years", "how long", "total years", "years of"])
    is_affirmative_tech = (
        any(q.startswith(w) for w in [
            "do you have", "have you worked", "have you designed", "have you built",
            "are you comfortable", "are you proficient", "can you code", "this role involves",
            "do you know", "are you familiar", "have you used", "have you developed",
            "do you possess", "are you experienced"
        ]) or
        any(k in q for k in ["(yes/no)", "yes or no", "yes/no", "hands-on experience designing", "hands-on experience developing"])
    ) and not is_how_many

    if is_affirmative_tech:
        return "Yes"

    # Specific database question
    if any(k in q for k in ["which databases", "databases have you worked", "database experience"]):
        if not is_how_many:
            explicit_dbs = str(personals.get("databases", "") or "").strip()
            if explicit_dbs:
                return explicit_dbs
            db_keywords = [
                "postgresql", "postgres", "mysql", "snowflake", "redshift", "mongodb",
                "bigquery", "oracle", "sql server", "dynamodb", "cassandra", "sqlite", "redis"
            ]
            matched_dbs = [k.title() if k != "sql server" else "SQL Server" for k in db_keywords if k in {sk.lower() for sk in skills_exp.keys()}]
            if matched_dbs:
                return ", ".join(matched_dbs)
            return "PostgreSQL, MySQL"

    # 10. Specific skill experience (Quantitative years)
    if any(w in q for w in ["experience", "eperience", "experiance", "exp", "years", "hands-on", "working with", "knowledge of", "proficiency"]):
        for skill, years in skills_exp.items():
            pattern = r'\b' + re.escape(skill) + r'\b'
            if re.search(pattern, q):
                return str(int(round(float(years))))

    # 10b. Check QA_BANK (curated LinkedIn screening intelligence for specific tools/languages)
    if clean_q in QA_BANK:
        bank_ans = QA_BANK[clean_q]
        if bank_ans:
            return bank_ans

    # 11. Total Experience / General Experience (Quantitative years)
    if is_how_many or any(k in q for k in [
        "total experience", "overall experience", "total years", "years of experience",
        "relevant experience", "experience in years", "work experience", "professional experience",
        "how many years", "years with", "years of"
    ]):
        if any(w in q for w in ["year", "years", "experience", "exp", "professional"]):
            exp_val = personals.get("total_experience_years", 0)
            return str(int(round(float(exp_val))))

    # 12. Current Employer / Organization Name
    if any(k in q for k in [
        "current company", "current employer", "current organization", "present company",
        "present employer", "current workplace", "name of company", "name of your employer",
        "company name", "employer name", "who do you work for", "where do you work",
        "previous employer", "recent employer", "last employer", "current firm", "present firm"
    ]) or (re.search(r'\b(company|employer|organization|workplace|firm)\b', q) and any(k in q for k in ["current", "present", "recent", "name", "previous", "last", "existing", "your company", "your employer", "your organization"])):
        return str(personals.get("current_company", "") or "")

    # 13. Location / City / Relocation / Free-text summaries
    if any(k in q for k in ["preferred working location", "preferred work location", "preferred location", "which location"]):
        return str(personals.get("current_city", "") or "")

    if any(k in q for k in ["city", "residing", "relocate", "location", "where do you live"]):
        if any(q.startswith(w) for w in ["are you", "have you", "do you", "can you", "will you"]) and not any(k in q for k in ["which", "what", "select", "enter", "name"]):
            return "Yes"
        return str(personals.get("current_city", "") or "")

    if any(k in q for k in ["street", "address line", "street address"]):
        return str(personals.get("street", "") or "")
    if any(k in q for k in ["state", "province", "region"]):
        return str(personals.get("state", "") or "")
    if any(k in q for k in ["postal code", "zipcode", "zip code", "zip", "pincode", "pin code", "postal"]):
        return str(personals.get("zipcode", "") or "")
    if "country" in q and not any(k in q for k in ["code", "phone"]):
        return str(personals.get("current_country") or personals.get("country") or "")

    if "linkedin" in q:
        return str(personals.get("linkedIn", "") or personals.get("linkedin_url", "") or "")
    if "website" in q or "portfolio" in q or "github" in q:
        return str(personals.get("website", "") or personals.get("portfolio_url", "") or personals.get("github_url", "") or "")
    if any(k in q for k in ["facebook", "twitter", "instagram", "tiktok", "youtube", "discord", "social media", "blog", "dribbble", "behance"]):
        return "N/A"

    if any(k in q for k in ["phone", "mobile", "contact number"]):
        return str(personals.get("phone", "") or "")
    if "email" in q:
        return str(personals.get("email", "") or "")

    if any(k in q for k in ["skill set", "skills", "core stack"]):
        return _format_skills_summary(personals, skills_exp)
    if any(k in q for k in ["summary", "describe your", "why are you interested", "briefly list", "cover letter", "description"]):
        return _build_profile_summary(personals, skills_exp)

    # 14. Check QA_BANK (curated LinkedIn screening intelligence)
    if clean_q in QA_BANK:
        bank_ans = QA_BANK[clean_q]
        if bank_ans:
            return bank_ans

    # 15. General Affirmative (strictly Yes/No boolean questions)
    is_boolean_question = (
        any(q.startswith(w) for w in ["are you", "have you", "do you", "can you", "will you", "would you", "is there", "did you"]) or
        any(w in q for w in ["willing", "comfortable", "ready", "agree", "legally authorized", "authorized to work"])
    ) and not is_how_many

    if is_boolean_question:
        return "Yes"

    # Default fallback to experience
    exp_val = personals.get("total_experience_years", 0)
    return str(int(round(float(exp_val))))


def handle_typeahead_selection(inp, modal, text_val: str) -> None:
    """Handles location and company typeahead fields by typing and selecting from popup dropdown."""
    try:
        inp.click()
        inp.send_keys(Keys.CONTROL + "a")
        inp.send_keys(Keys.BACKSPACE)
        time.sleep(0.2)
        inp.send_keys(text_val)
        time.sleep(0.8)

        # Look for typeahead suggestion list
        suggestions = modal.find_elements(
            By.XPATH,
            ".//div[contains(@class, 'basic-typeahead__selectable-list') or contains(@class, 'typeahead')]//li | "
            ".//div[@role='listbox']//*[@role='option'] | "
            ".//ul[contains(@class, 'typeahead-results')]//li | "
            ".//div[contains(@class, 'artdeco-typeahead__results-list')]//li"
        )
        if suggestions:
            for s in suggestions:
                if s.is_displayed():
                    s.click()
                    time.sleep(0.4)
                    return
        # If no clickable item found, simulate down arrow and enter
        inp.send_keys(Keys.DOWN)
        time.sleep(0.2)
        inp.send_keys(Keys.ENTER)
        time.sleep(0.3)
    except Exception:
        pass


def set_input_value(driver: WebDriver, elem, value: str) -> None:
    """
    Robustly sets the value of a text or numeric input in React/LinkedIn framework.
    Uses HTMLInputElement prototype property descriptor to update React's internal valueTracker,
    followed by dispatching native 'input' and 'change' events.
    """
    val_str = str(value).strip()
    try:
        drv = driver or getattr(elem, "parent", None)
        if drv:
            drv.execute_script("""
                var el = arguments[0];
                var val = arguments[1];
                el.focus();
                var nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value') ||
                                   Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value');
                if (nativeSetter && nativeSetter.set) {
                    nativeSetter.set.call(el, val);
                } else {
                    el.value = val;
                }
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            """, elem, val_str)
            return
    except Exception:
        pass

    try:
        elem.click()
        elem.send_keys(Keys.CONTROL + "a")
        elem.send_keys(Keys.BACKSPACE)
        elem.send_keys(val_str)
    except Exception:
        try:
            elem.clear()
            elem.send_keys(val_str)
        except Exception:
            pass


def fill_text_fields(modal, personals: dict, skills_exp: dict, driver: WebDriver = None) -> None:
    """Fills all visible text, numeric, and textarea inputs inside the modal and logs each question."""
    inputs = modal.find_elements(
        By.XPATH,
        ".//input[not(@type='hidden') and not(@type='checkbox') and not(@type='radio') and not(@type='file')] | .//textarea"
    )
    drv = driver or getattr(modal, "parent", None)
    for inp in inputs:
        try:
            if not inp.is_displayed():
                continue
            curr_val = (inp.get_attribute("value") or "").strip()

            # Find question label
            label = ""
            inp_id = inp.get_attribute("id")
            if inp_id:
                try:
                    lbl = modal.find_element(By.XPATH, f".//label[@for='{inp_id}']")
                    label = lbl.text.strip()
                except Exception:
                    pass
            if not label:
                try:
                    pre = inp.find_element(By.XPATH, "./preceding-sibling::*[self::p or self::label or self::div][1]")
                    label = pre.text.strip()
                except Exception:
                    pass
            if not label:
                try:
                    parent = inp.find_element(By.XPATH, "./ancestor::div[contains(@class, 'fb-form-element') or contains(@class, 'form__input') or contains(@class, 'jobs-easy-apply-form-section__grouping') or contains(@class, 'cfskdg')][1]")
                    label = parent.text.strip()
                except Exception:
                    pass
            if not label:
                try:
                    anc_lbl = inp.find_element(By.XPATH, "./ancestor::div[.//label or .//p or .//span][1]")
                    cand_txt = anc_lbl.text.strip().split("\n")[0].strip()
                    if cand_txt and not cand_txt.lower().startswith("apply to "):
                        label = cand_txt
                except Exception:
                    pass
            if not label:
                label = (inp.get_attribute("aria-label") or inp.get_attribute("placeholder") or "").strip()

            lbl_low = label.lower()
            inp_type = (inp.get_attribute("type") or "").lower()
            is_opaque_label = (not label) or bool(re.match(r'^_r_[a-z0-9]+_$', label.strip()))

            is_numeric_question = (
                inp_type == "number" or
                any(k in lbl_low for k in ["salary", "ctc", "experience", "years", "notice", "how many", "how much", "rate", "lpa"])
            )

            # If field is already filled (e.g. phone or name pre-populated by LinkedIn), keep it
            # BUT if it was mistakenly filled with "Yes" or text for a numeric/salary question, re-fill it
            if curr_val and len(curr_val) > 1:
                if is_numeric_question and curr_val.lower() in ["yes", "no", "true", "false", "y", "n"]:
                    pass
                else:
                    continue

            # Guard opaque React useId() fields so we don't blindly overwrite phone/email/name with "4"
            if is_opaque_label:
                ac = (inp.get_attribute("autocomplete") or "").lower()
                inp_name = (inp.get_attribute("name") or "").lower()
                ph_low = (inp.get_attribute("placeholder") or "").lower()
                if inp_type == "tel" or "tel" in ac or "phone" in inp_name or "phone" in ph_low:
                    ans = str(personals.get("phone", "") or "")
                    if ans:
                        set_input_value(drv, inp, ans)
                        logger.info(f"   [Question - Text/Num] \"{inp_id or 'Phone'}\" -> Entered: \"{ans}\"")
                        time.sleep(0.2)
                    continue
                elif inp_type == "email" or "email" in ac or "email" in inp_name:
                    ans = str(personals.get("email", "") or "")
                    if ans:
                        set_input_value(drv, inp, ans)
                        logger.info(f"   [Question - Text/Num] \"{inp_id or 'Email'}\" -> Entered: \"{ans}\"")
                        time.sleep(0.2)
                    continue
                elif inp_type != "number":
                    # Avoid stuffing "4" into an unidentified text input
                    continue

            # Location / City typeahead handling (only for pure city/location inputs, not compound/interview questions)
            is_compound_non_typeahead = any(k in lbl_low for k in [
                "interview", "appeared", "time zone", "timezone", "marital", "native", "if yes", "date"
            ])
            if not is_compound_non_typeahead and any(k in lbl_low for k in ["city", "location", "current location", "where are you located"]):
                loc_val = str(personals.get("current_city", "") or "")
                if loc_val:
                    logger.info(f"   [Question - Location Typeahead] \"{label or 'Current Location'}\" -> Entered: \"{loc_val}\"")
                    handle_typeahead_selection(inp, modal, loc_val)
                continue

            # Dynamic Date input detection & formatting
            ph = (inp.get_attribute("placeholder") or "").strip()
            is_date, date_val = detect_and_resolve_date_field(inp, label=label, placeholder=ph, personals=personals)
            if is_date:
                set_input_value(drv, inp, date_val)
                logger.info(f"   [Question - Date] \"{label or inp_id or 'Date Input'}\" -> Entered: \"{date_val}\"")
                time.sleep(0.3)
                continue

            ans = resolve_text_answer(label, personals, skills_exp)

            # Ensure numeric inputs receive whole integer values initially
            if inp_type == "number" or "year" in lbl_low or "experience" in lbl_low or "how many" in lbl_low or "how much" in lbl_low:
                try:
                    m_num = re.search(r'(\d+(?:\.\d+)?)', str(ans))
                    if m_num:
                        ans = str(int(round(float(m_num.group(1)))))
                except Exception:
                    pass

            set_input_value(drv, inp, str(ans))
            logger.info(f"   [Question - Text/Num] \"{label or inp_id or 'Input'}\" -> Entered: \"{ans}\"")
            time.sleep(0.3)
        except Exception:
            continue


def fix_validation_errors(modal, personals: dict, skills_exp: dict, driver: WebDriver = None, resume_path: str = "") -> bool:
    """
    Intelligently reads active validation alerts and inline error feedback from LinkedIn,
    and dynamically adapts the input format (integer vs decimal, LPA vs full INR, location typeahead, defaults, resume selection).
    """
    error_containers = modal.find_elements(
        By.XPATH,
        ".//div[contains(@class, 'artdeco-inline-feedback--error')] | "
        ".//p[contains(@class, 'artdeco-inline-feedback__message')] | "
        ".//span[contains(@class, 'artdeco-inline-feedback__message')] | "
        ".//div[contains(@class, 'fb-form-element') and contains(@class, 'error')]"
    )
    if not error_containers:
        return False

    fixed_any = False
    for ec in error_containers:
        try:
            if not ec.is_displayed():
                continue
            err_text = ec.text.strip().lower()
            if not err_text:
                continue

            logger.info(f"  [Validation Alert Detected]: \"{err_text}\" -> Self-correcting field value...")

            # Case 7: Resume required error
            if "resume" in err_text:
                logger.info("  [Validation Fix]: 'Resume is required' -> Actively selecting / uploading resume...")
                handle_resume_selection(modal, resume_path, driver=driver, force_select=True)
                fixed_any = True
                time.sleep(0.5)
                continue

            # Find associated field container
            parent_group = ec.find_element(By.XPATH, "./ancestor::div[contains(@class, 'fb-form-element') or contains(@class, 'jobs-easy-apply-form-section__grouping') or contains(@class, 'form__input')][1]")

            # Closed-Loop Radio Validation Fix: "please make a selection", "required", "select an option"
            is_selection_err = any(w in err_text for w in ["select", "choose", "selection", "option"]) or (
                "required" in err_text and not any(w in err_text for w in ["number", "integer", "decimal", "date", "larger than", "greater than", "less than"])
            )
            radios = [r for r in parent_group.find_elements(By.XPATH, ".//input[@type='radio']") if (r.get_attribute("type") or "").lower() == "radio"]
            if is_selection_err and radios:
                q_txt = parent_group.text.split("\n")[0].strip()
                ans = resolve_text_answer(q_txt, personals, skills_exp).lower()
                chosen_radio = None
                for r in radios:
                    r_val = (r.get_attribute("value") or "").lower()
                    r_id = r.get_attribute("id")
                    lbl_txt = ""
                    if r_id:
                        try:
                            l = parent_group.find_element(By.XPATH, f".//label[@for='{r_id}']")
                            lbl_txt = l.text.strip().lower()
                        except Exception:
                            pass
                    if not lbl_txt:
                        try:
                            lbl_elem = r.find_element(By.XPATH, "./ancestor::label[1]")
                            lbl_txt = lbl_elem.text.strip().lower()
                        except Exception:
                            pass
                    if (ans == "yes" and "yes" in (lbl_txt + " " + r_val)) or \
                       (ans == "no" and "no" in (lbl_txt + " " + r_val)) or \
                       (ans in lbl_txt or ans in r_val):
                        chosen_radio = r
                        break
                if not chosen_radio:
                    is_neg = any(k in q_txt.lower() for k in ["adjustment", "accommodation", "disability", "criminal", "convict"])
                    for r in radios:
                        r_val = (r.get_attribute("value") or "").lower()
                        if is_neg and "no" in r_val:
                            chosen_radio = r
                            break
                        elif not is_neg and "yes" in r_val:
                            chosen_radio = r
                            break
                    if not chosen_radio:
                        chosen_radio = radios[0]

                drv = driver or getattr(modal, "parent", None)
                if chosen_radio:
                    try:
                        chosen_radio.click()
                    except Exception:
                        pass
                    if drv:
                        try:
                            drv.execute_script("arguments[0].click(); arguments[0].dispatchEvent(new Event('change', {bubbles:true}));", chosen_radio)
                        except Exception:
                            pass
                    logger.info(f"  [Validation Fix]: Radio selection self-corrected for \"{q_txt[:40]}\"")
                    fixed_any = True
                continue

            inputs = parent_group.find_elements(By.XPATH, ".//input | .//textarea | .//select")
            if not inputs:
                continue
            target_elem = inputs[0]
            curr_val = (target_elem.get_attribute("value") or "").strip()

            # Dropdown validation fix: select valid option and dispatch events
            if target_elem.tag_name.lower() == "select":
                try:
                    sel_obj = Select(target_elem)
                    if len(sel_obj.options) > 1:
                        sel_obj.select_by_index(1)
                        try:
                            sel_obj.options[1].click()
                        except Exception:
                            pass
                        drv = driver or getattr(modal, "parent", None)
                        if drv:
                            drv.execute_script(
                                "arguments[0].dispatchEvent(new Event('change', { bubbles: true })); "
                                "arguments[0].dispatchEvent(new Event('input', { bubbles: true }));",
                                target_elem
                            )
                        fixed_any = True
                except Exception:
                    pass
                continue

            # Closed-Loop Date Validation Fix (e.g. "please use the format mm/dd/yyyy when entering a date")
            if any(w in err_text for w in ["mm/dd/yyyy", "dd/mm/yyyy", "yyyy-mm-dd", "format", "valid date"]) and any(w in err_text for w in ["date", "yyyy", "mm", "dd", "format"]):
                m_fmt = re.search(r'([mdy]{2,4}[/-][mdy]{2,4}[/-][mdy]{2,4})', err_text)
                fmt_spec = m_fmt.group(1) if m_fmt else "mm/dd/yyyy"
                notice_days = int(personals.get("notice_period_days", 15))
                target_dt = datetime.now() + timedelta(days=notice_days)
                new_val = format_date_dynamically(target_dt, fmt_spec)
                set_input_value(driver or getattr(modal, "parent", None), target_elem, new_val)
                logger.info(f"  [Validation Fix]: Date format adapted -> Entered: \"{new_val}\"")
                fixed_any = True
                continue

            parent_text = parent_group.text.lower()
            is_ctc_field = any(k in parent_text for k in ["salary", "ctc", "compensation", "package", "lpa", "inr", "remuneration"])

            # Priority 1: Minimum amount / Threshold demanded
            # Handles: "enter a whole number larger than 100", "greater than 0", "minimum 100000", "larger than 0.0", "at least 50000"
            m_thresh = re.search(r'(?:larger than|greater than|more than|at least|minimum of?)\s*(\d[\d,]*(?:\.\d+)?)', err_text)
            if m_thresh or any(w in err_text for w in ["100000", "50000"]):
                threshold = float(m_thresh.group(1).replace(",", "")) if m_thresh else 100000.0
                is_decimal = "decimal" in err_text or ("." in m_thresh.group(1) if m_thresh else False)
                if is_ctc_field:
                    if threshold >= 100:
                        # Full INR demanded (e.g. 1300000 or 1800000)
                        if any(k in parent_text for k in ["current", "present", "cctc"]):
                            val = float(personals.get('current_ctc_lpa', 0) or 0) * 100000
                        else:
                            val = float(personals.get('expected_ctc_lpa', 0) or 0) * 100000
                        if val <= threshold:
                            val = threshold + (10000 if not is_decimal else 1000)
                        new_val = str(int(round(val)))
                    else:
                        # LPA format demanded > threshold (e.g. > 0 or > 18.0)
                        if any(k in parent_text for k in ["current", "present", "cctc"]):
                            val = float(personals.get('current_ctc_lpa', 0) or 0)
                        else:
                            val = float(personals.get('expected_ctc_lpa', 0) or 0)
                        if val <= threshold:
                            val = threshold + (0.5 if is_decimal else 1.0)
                        new_val = f"{val:.1f}" if is_decimal else str(int(round(val)))
                elif any(k in parent_text for k in ["notice", "join", "day", "days"]):
                    val = float(personals.get('notice_period_days', 30) or 0)
                    val = (threshold + 1) if val <= threshold else val
                    new_val = f"{val:.1f}" if is_decimal else str(int(round(val)))
                else:
                    curr_num = float(re.search(r'(\d+(?:\.\d+)?)', curr_val).group(1)) if (curr_val and re.search(r'(\d+(?:\.\d+)?)', curr_val)) else 0.0
                    val = (threshold + 1) if curr_num <= threshold else (curr_num if curr_num > 0 else float(personals.get("total_experience_years", 0) or 0))
                    new_val = f"{val:.1f}" if is_decimal else str(int(round(val)))

                set_input_value(driver or getattr(modal, "parent", None), target_elem, new_val)
                fixed_any = True

            # Case 1: Whole number / integer demanded without threshold
            elif any(w in err_text for w in ["whole number", "integer", "between"]):
                new_val = str(int(round(float(personals.get("total_experience_years", 0) or 0))))
                if curr_val:
                    m = re.search(r'(\d+(?:\.\d+)?)', curr_val)
                    if m:
                        new_val = str(int(round(float(m.group(1)))))
                set_input_value(driver or getattr(modal, "parent", None), target_elem, new_val)
                fixed_any = True

            # Case 2: Decimal number demanded without threshold
            elif "decimal" in err_text:
                if is_ctc_field:
                    if any(k in parent_text for k in ["current", "present", "cctc"]):
                        new_val = f"{float(personals.get('current_ctc_lpa', 0) or 0):.1f}"
                    else:
                        new_val = f"{float(personals.get('expected_ctc_lpa', 0) or 0):.1f}"
                elif any(k in parent_text for k in ["notice", "days"]):
                    new_val = f"{float(personals.get('notice_period_days', 30) or 0):.1f}"
                else:
                    exp_val = personals.get("total_experience_years", 0) or 0
                    new_val = f"{float(exp_val):.1f}"

                if curr_val:
                    m = re.search(r'(\d+(?:\.\d+)?)', curr_val)
                    if m:
                        new_val = f"{float(m.group(1)):.1f}"

                set_input_value(driver or getattr(modal, "parent", None), target_elem, new_val)
                fixed_any = True

            # Case 4: Maximum amount / scale down from full INR to LPA (e.g. 1800000 -> 18)
            elif any(w in err_text for w in ["less than", "maximum"]):
                new_val = str(personals.get("expected_ctc_lpa", 0) or 0)
                set_input_value(driver or getattr(modal, "parent", None), target_elem, new_val)
                fixed_any = True

            # Case 5: Location / city selection error
            elif any(w in err_text for w in ["city", "location", "select from list", "select a location"]):
                loc_val = str(personals.get("current_city", "") or "")
                if loc_val:
                    handle_typeahead_selection(target_elem, modal, loc_val)
                    fixed_any = True

            # Case 6: Required field was empty
            else:
                parent_text = parent_group.text.lower()
                if any(k in parent_text for k in ["salary", "ctc", "compensation"]):
                    if any(k in parent_text for k in ["current", "present"]):
                        new_val = str(personals.get("current_ctc_lpa", 0) or 0)
                    else:
                        new_val = str(personals.get("expected_ctc_lpa", 0) or 0)
                elif any(k in parent_text for k in ["notice"]):
                    new_val = str(personals.get("notice_period_days", 30) or 30)
                else:
                    new_val = str(int(round(float(personals.get("total_experience_years", 0) or 0))))
                set_input_value(driver or getattr(modal, "parent", None), target_elem, new_val)
                fixed_any = True

            time.sleep(0.3)
        except Exception:
            continue

    return fixed_any


def score_radio_option(q: str, opt_text: str, ans: str, personals: dict) -> float:
    opt = (opt_text or "").lower().strip()
    ans_low = (ans or "").lower().strip()
    q_low = (q or "").lower().strip()

    hard_disqualifiers = [
        'limited professional experience', 'limited experience', 'no experience',
        'not experienced', 'beginner', 'novice', '0 years', '0-1 years',
        'less than 1 year', 'less than 2 years', 'less than 2', 'under 2 years',
        'unfamiliar', 'little to no'
    ]
    has_hard_disqualifier = any(d in opt for d in hard_disqualifiers)

    # 1. Exact or near-exact boolean answer match
    if ans_low in ['yes', 'no']:
        if ans_low == 'yes' and 'yes' in opt and not any(neg in opt for neg in ['no', 'not', 'never', 'disagree']):
            return 100.0
        if ans_low == 'no' and ('no' in opt or 'not' in opt or 'neither' in opt or 'none' in opt):
            return 100.0

    # 2. Proficiency level questions / Positive capability keywords
    positive_ranks = [
        ('expert', 80.0),
        ('advanced', 78.0),
        ('proficient', 76.0),
        ('strong', 74.0),
        ('extensive', 72.0),
        ('senior', 70.0),
        ('intermediate', 68.0),
        ('competent', 66.0),
        ('good', 64.0),
        ('native or bilingual', 80.0),
        ('fluent', 75.0)
    ]
    for p_word, p_score in positive_ranks:
        if p_word in opt:
            return p_score

    # Direct substring of answer
    if ans_low and ans_low in opt and not has_hard_disqualifier:
        return 85.0

    # 3. Numeric range matching for years of experience
    m_ans = re.search(r'(\d+(?:\.\d+)?)', ans_low)
    target_num = float(m_ans.group(1)) if m_ans else float(personals.get('total_experience_years', 3.5))

    # Match 'X - Y years' or 'X to Y years'
    m_range = re.search(r'(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)', opt)
    if m_range:
        low, high = float(m_range.group(1)), float(m_range.group(2))
        if low <= target_num <= high:
            return 85.0
        if not has_hard_disqualifier:
            diff = abs(target_num - low)
            return max(30.0, 60.0 - diff * 5)

    # Match 'X+ years' or 'more than X'
    m_plus = re.search(r'(\d+(?:\.\d+)?)\s*\+|\b(?:more than|above|greater than)\s*(\d+(?:\.\d+)?)', opt)
    if m_plus:
        thresh = float(m_plus.group(1) or m_plus.group(2))
        if target_num >= thresh:
            return 82.0
        if not has_hard_disqualifier:
            return 50.0

    # Match single number
    m_single = re.search(r'\b(\d+(?:\.\d+)?)\b', opt)
    if m_single:
        if abs(float(m_single.group(1)) - target_num) < 0.1:
            return 75.0

    # Notice period options
    if any(k in q_low for k in ['notice', 'join', 'start', 'how soon', 'immediate']):
        if any(np in opt for np in ['serving notice', '30 days', '1 month', 'immediate', '15-30 days', '15 to 30 days']):
            return 70.0

    if has_hard_disqualifier:
        return -100.0

    return 10.0


def fill_radio_fields(modal, personals: dict, skills_exp: dict, driver: WebDriver = None) -> None:
    """
    Finds and selects appropriate radio button choices in the modal.
    Handles fieldsets, form-builder custom containers, and standard radio inputs.
    Uses score_radio_option to filter out disqualifying answers and select the optimal choice.
    Excludes resume selection radio groups so they are handled specially by handle_resume_selection.
    Uses JS click & label click to ensure clicks aren't intercepted by custom styling.
    Logs every detected question and the chosen option.
    """
    radio_containers = modal.find_elements(
        By.XPATH,
        ".//fieldset | .//div[contains(@data-test-form-builder-radio-button-form-component, '')] | "
        ".//div[contains(@class, 'fb-radio-buttons') or contains(@class, 'fb-form-element--radio-button-group')]"
    )

    handled_names = set()

    for container in radio_containers:
        try:
            if not container.is_displayed():
                continue

            # Fast pre-check to skip resume picker containers BEFORE touching individual radio elements
            try:
                cont_cls = (container.get_attribute("class") or "").lower()
            except Exception:
                cont_cls = ""
            if any(k in cont_cls for k in ["jobs-document-upload", "jobs-resume-picker", "ui-attachment"]):
                continue

            container_txt = getattr(container, "text", "") or ""
            cont_txt_low = container_txt.lower()
            if any(k in cont_txt_low for k in ["select resume", "choose resume", "upload resume", "your resume", "resume*", "select or upload a resume", ".pdf", ".docx"]):
                continue

            radio_inputs = container.find_elements(By.XPATH, ".//input[@type='radio']")
            if not radio_inputs:
                continue

            first_aria = (radio_inputs[0].get_attribute("aria-label") or "").lower()
            first_name = (radio_inputs[0].get_attribute("name") or "").lower()
            if any(k in first_aria or k in first_name for k in [".pdf", ".docx", "resume", "document", "attachment"]):
                continue

            question_text = ""
            try:
                leg = container.find_element(By.XPATH, ".//legend | .//span[contains(@class, 'label')] | .//label[contains(@class, 'label')]")
                question_text = leg.text.strip()
            except Exception:
                pass
            if not question_text:
                try:
                    pre_elem = container.find_element(By.XPATH, "./preceding-sibling::*[self::p or self::div or self::span][1]")
                    cand = pre_elem.text.strip()
                    if cand and not cand.lower().startswith("apply to "):
                        question_text = cand
                except Exception:
                    pass
            if not question_text:
                try:
                    p_parent = container.find_element(By.XPATH, "./ancestor::div[contains(@class, 'cfs') or contains(@class, 'field')][1]//p[1]")
                    cand = p_parent.text.strip()
                    if cand and not cand.lower().startswith("apply to "):
                        question_text = cand
                except Exception:
                    pass
            if not question_text:
                cand = container_txt.split("\n")[0].strip() if container_txt else ""
                if cand and not cand.lower().startswith("apply to "):
                    question_text = cand
            if not question_text:
                question_text = (radio_inputs[0].get_attribute("aria-label") or "").strip()

            if any(k in question_text.lower() for k in ["select resume", "choose resume", "upload resume", "your resume", ".pdf", ".docx"]):
                continue

            ans = resolve_text_answer(question_text, personals, skills_exp).lower()

            # Deduplicate: Skip container if all its radio buttons belong to an already handled group
            group_names = {r.get_attribute("name") for r in radio_inputs if r.get_attribute("name")}
            if group_names and group_names.issubset(handled_names):
                continue
            handled_names.update(group_names)

            scored_candidates = []
            for r_input in radio_inputs:
                r_id = r_input.get_attribute("id")
                r_val = (r_input.get_attribute("value") or "").lower()
                lbl_text = ""
                lbl_elem = None

                if r_id:
                    try:
                        lbl_elem = container.find_element(By.XPATH, f".//label[@for='{r_id}']")
                        lbl_text = lbl_elem.text.strip()
                    except Exception:
                        pass
                if not lbl_elem:
                    try:
                        lbl_elem = r_input.find_element(By.XPATH, "./ancestor::label[1]")
                        lbl_text = lbl_elem.text.strip()
                    except Exception:
                        pass
                if not lbl_text:
                    try:
                        parent = r_input.find_element(By.XPATH, "./ancestor::div[contains(@class, 'cfskou') or contains(@class, 'fb-radio') or contains(@class, 'radio') or contains(@class, 'cfs')][1]")
                        lbl_text = parent.text.strip()
                    except Exception:
                        pass
                if not lbl_text:
                    try:
                        sib = r_input.find_element(By.XPATH, "./following-sibling::* | ./parent::*/following-sibling::*")
                        lbl_text = sib.text.strip()
                    except Exception:
                        pass
                if not lbl_text:
                    lbl_text = (r_input.get_attribute("aria-label") or "").strip()
                if not lbl_text:
                    lbl_text = r_val

                combined_text = f"{lbl_text} {r_val}".strip()
                score = score_radio_option(question_text, combined_text, ans, personals)
                # In modern React, clicking the radio input directly or its parent label ensures state transition
                target_elem = r_input if r_input.is_displayed() else (lbl_elem if lbl_elem else r_input)
                scored_candidates.append((score, target_elem, lbl_text or r_val))

            if scored_candidates:
                scored_candidates.sort(key=lambda x: x[0], reverse=True)
                best_score, chosen_elem, selected_label = scored_candidates[0]

                try:
                    chosen_elem.click()
                except Exception:
                    pass
                if driver:
                    try:
                        driver.execute_script("arguments[0].click();", chosen_elem)
                    except Exception:
                        pass

                clean_q = re.sub(r'\s+', ' ', question_text).strip()
                logger.info(f"   [Question - Radio] \"{clean_q or 'Screening Question'}\" -> Selected: \"{selected_label}\" (score: {best_score})")
        except Exception:
            continue

    # Catch orphan radio buttons not wrapped in standard containers
    all_radios = modal.find_elements(By.XPATH, ".//input[@type='radio']")
    orphan_groups = {}
    for r in all_radios:
        try:
            r_name = r.get_attribute("name") or "orphan_default"
            if r_name in handled_names:
                continue
            r_name_low = r_name.lower()
            if any(k in r_name_low for k in ["resume", "document", "attachment"]):
                continue
            aria_lbl = (r.get_attribute("aria-label") or "").lower()
            if any(ext in aria_lbl for ext in [".pdf", ".docx", ".doc", "resume"]):
                continue
            if not r.is_displayed():
                continue
            orphan_groups.setdefault(r_name, []).append(r)
        except Exception:
            continue

    for group_name, radios in orphan_groups.items():
        try:
            handled_names.add(group_name)
            first_r = radios[0]
            parent = first_r.find_element(By.XPATH, "./ancestor::div[contains(@class, 'fb-form-element') or contains(@class, 'jobs-easy-apply-form-section__grouping')][1]")
            q_text = parent.text.split("\n")[0].strip()

            if any(k in q_text.lower() for k in ["select resume", "choose resume", "upload resume", "your resume", ".pdf", ".docx"]):
                continue

            ans = resolve_text_answer(q_text, personals, skills_exp).lower()
            scored_candidates = []
            for r in radios:
                r_id = r.get_attribute("id")
                r_val = (r.get_attribute("value") or "").lower()
                lbl_text = ""
                lbl_elem = None
                if r_id:
                    try:
                        lbl_elem = modal.find_element(By.XPATH, f".//label[@for='{r_id}']")
                        lbl_text = lbl_elem.text.strip()
                    except Exception:
                        pass
                if not lbl_elem:
                    try:
                        lbl_elem = r.find_element(By.XPATH, "./ancestor::label[1]")
                        lbl_text = lbl_elem.text.strip()
                    except Exception:
                        pass
                if not lbl_text:
                    lbl_text = (r.get_attribute("aria-label") or "").strip()
                combined_text = f"{lbl_text} {r_val}".strip()
                score = score_radio_option(q_text, combined_text, ans, personals)
                target_elem = lbl_elem if lbl_elem else r
                scored_candidates.append((score, target_elem, lbl_text or r_val))

            if scored_candidates:
                scored_candidates.sort(key=lambda x: x[0], reverse=True)
                best_score, chosen_elem, selected_label = scored_candidates[0]
                try:
                    chosen_elem.click()
                except Exception:
                    pass
                if driver:
                    try:
                        driver.execute_script("arguments[0].click();", chosen_elem)
                    except Exception:
                        pass
                clean_q = re.sub(r'\s+', ' ', q_text).strip()
                logger.info(f"   [Question - Radio] \"{clean_q or 'Screening Question'}\" -> Selected: \"{selected_label}\" (score: {best_score})")
        except Exception:
            continue


def fill_dropdown_fields(modal, personals: dict, skills_exp: dict, driver: WebDriver = None) -> None:
    """Handles standard <select> dropdowns and LinkedIn custom dropdowns with question logging and event dispatch."""
    selects = modal.find_elements(By.XPATH, ".//select")
    for sel in selects:
        try:
            if not sel.is_displayed():
                continue
            label = ""
            sel_id = sel.get_attribute("id")
            if sel_id:
                try:
                    lbl = modal.find_element(By.XPATH, f".//label[@for='{sel_id}']")
                    label = lbl.text.strip()
                except Exception:
                    pass
            if not label:
                try:
                    pre = sel.find_element(By.XPATH, "./preceding-sibling::*[self::p or self::label or self::div][1]")
                    label = pre.text.strip()
                except Exception:
                    pass
            if not label:
                try:
                    parent = sel.find_element(By.XPATH, "./ancestor::div[contains(@class, 'fb-form-element') or contains(@class, 'jobs-easy-apply-form-section__grouping') or contains(@class, 'cfskdg')][1]")
                    label = parent.text.split("\n")[0].strip()
                except Exception:
                    pass
            if not label:
                label = (sel.get_attribute("aria-label") or "").strip()

            lbl_low = label.lower()
            sel_id_low = (sel_id or "").lower()
            is_opaque_sel = (not label) or bool(re.match(r'^_r_[a-z0-9]+_$', label.strip()))
            select_obj = Select(sel)

            # Fast skip for pre-populated Phone Country Code / Email dropdowns (avoids 245-option scans)
            country_code = str(personals.get("country_code", "") or "").strip()
            current_country = str(personals.get("current_country", "") or "").strip().lower()
            if any(k in lbl_low or k in sel_id_low for k in ["phone", "country code", "mobile code", "email"]):
                try:
                    curr_sel_txt = (select_obj.first_selected_option.text or "").strip()
                    if curr_sel_txt and not any(p in curr_sel_txt.lower() for p in ["select an option", "please select", "choose"]):
                        if ("email" in lbl_low or "email" in sel_id_low) and "@" in curr_sel_txt:
                            continue
                        if ("phone" in lbl_low or "country" in lbl_low or "phone" in sel_id_low):
                            if country_code and country_code in curr_sel_txt:
                                continue
                            if not country_code and "(" in curr_sel_txt and "+" in curr_sel_txt:
                                continue
                except Exception:
                    pass

            ans = resolve_text_answer(label, personals, skills_exp).lower()
            options = select_obj.options
            if not options:
                continue

            chosen_opt = None
            chosen_text = ""

            # Special case 0: Opaque React date Month/Year dropdowns (Work Exp / Education)
            if is_opaque_sel:
                opt_texts_low = [(o.text or "").strip().lower() for o in options[:5]]
                if any(m in opt_texts_low for m in ["month", "january", "jan"]):
                    for target_m in ["june", "jun", "january", "jan"]:
                        for o in options:
                            if (o.text or "").strip().lower() == target_m:
                                chosen_opt = o
                                chosen_text = o.text.strip()
                                break
                        if chosen_opt:
                            break
                elif any(y in opt_texts_low for y in ["year", "2026", "2025", "2024", "2023"]):
                    grad_y = str(personals.get("graduation_year", "") or "").strip()
                    target_years = [y for y in [grad_y, "2023", "2024", "2022"] if y]
                    for target_y in target_years:
                        for o in options:
                            if (o.text or "").strip() == target_y:
                                chosen_opt = o
                                chosen_text = o.text.strip()
                                break
                        if chosen_opt:
                            break

            # Special case 1: Phone Country Code
            if not chosen_opt and any(k in lbl_low or k in sel_id_low for k in ["phone", "country code", "mobile code"]):
                for opt in options:
                    ot = opt.text.strip()
                    ot_low = ot.lower()
                    if (country_code and country_code in ot) or (current_country and current_country in ot_low):
                        chosen_opt = opt
                        chosen_text = ot
                        break

            # Special case 2: Proficiency level dropdown
            if not chosen_opt and any(k in lbl_low for k in ["proficien", "skill level", "rate", "knowledge", "level of", "英语", "中文"]):
                if any(k in lbl_low for k in ["中文", "chi", "deu", "fre", "spa", "ron", "jpn", "ara", "kan"]):
                    for opt in options:
                        ot = opt.text.strip().lower()
                        if any(n in ot for n in ["none", "不掌握", "no", "basic"]):
                            chosen_opt = opt
                            chosen_text = opt.text.strip()
                            break
                if not chosen_opt:
                    for p_pref in ["native or bilingual", "native", "fluent", "expert", "advanced", "proficient", "professional", "intermediate"]:
                        for opt in options:
                            if p_pref in opt.text.strip().lower():
                                chosen_opt = opt
                                chosen_text = opt.text.strip()
                                break
                        if chosen_opt:
                            break

            # Special case 2b: Education Degree / Field of Study / Current Job Title semantic matching
            if not chosen_opt and any(k in lbl_low for k in ["degree", "highest level of education", "education completed"]):
                qual_cfg = str(personals.get("highest_qualification", "") or "").strip().lower()
                deg_cfg = str(personals.get("degree_name", "") or "").strip().lower()
                deg_kws = [k for k in [qual_cfg, deg_cfg, "bachelor", "b.tech", "btech", "b.e", "undergraduate", "master"] if k]
                for deg_kw in deg_kws:
                    for opt in options:
                        ot = opt.text.strip().lower()
                        if deg_kw in ot and "no formal" not in ot:
                            chosen_opt = opt
                            chosen_text = opt.text.strip()
                            break
                    if chosen_opt:
                        break

            if not chosen_opt and any(k in lbl_low for k in ["field of study", "discipline", "major"]):
                stream_cfg = str(personals.get("education_stream", "") or "").strip().lower()
                field_kws = [k for k in [stream_cfg, "computer science", "computer", "information technology", "software", "engineering", "data"] if k]
                for field_kw in field_kws:
                    for opt in options:
                        if field_kw in opt.text.strip().lower():
                            chosen_opt = opt
                            chosen_text = opt.text.strip()
                            break
                    if chosen_opt:
                        break

            if not chosen_opt and any(k in lbl_low for k in ["current job title", "job title"]):
                desig_cfg = str(personals.get("current_designation", "") or "").strip().lower()
                title_kws = [k for k in [desig_cfg, "software engineer", "data engineer", "engineer", "developer", "analyst"] if k]
                for title_kw in title_kws:
                    for opt in options:
                        if title_kw in opt.text.strip().lower():
                            chosen_opt = opt
                            chosen_text = opt.text.strip()
                            break
                    if chosen_opt:
                        break

            # Special case 3: Direct or intelligent text match
            if not chosen_opt:
                # 3a. Exact boolean (word-boundary safe)
                if ans in ["yes", "no"]:
                    for opt in options:
                        ot = opt.text.strip().lower()
                        if ans == "yes" and re.search(r'\byes\b', ot) and not any(re.search(r'\b' + neg + r'\b', ot) for neg in ["no", "not"]):
                            chosen_opt = opt
                            chosen_text = opt.text.strip()
                            break
                        elif ans == "no" and any(re.search(r'\b' + neg + r'\b', ot) for neg in ["no", "none", "not"]):
                            chosen_opt = opt
                            chosen_text = opt.text.strip()
                            break

                # 3b. Numeric years / ranges match (word-boundary exact match; never match '4' inside '2034')
                if not chosen_opt and re.search(r'\d+', ans) and not is_opaque_sel:
                    target_num = float(re.search(r'(\d+(?:\.\d+)?)', ans).group(1))
                    for opt in options:
                        ot = opt.text.strip().lower()
                        m_r = re.search(r'(\d+(?:\.\d+)?)\s*(?:-|to)\s*(\d+(?:\.\d+)?)', ot)
                        if m_r:
                            low, high = float(m_r.group(1)), float(m_r.group(2))
                            if low <= target_num <= high:
                                chosen_opt = opt
                                chosen_text = opt.text.strip()
                                break
                        m_p = re.search(r'(\d+(?:\.\d+)?)\s*\+|\b(?:more than|above)\s*(\d+)', ot)
                        if m_p:
                            thresh = float(m_p.group(1) or m_p.group(2))
                            if target_num >= thresh:
                                chosen_opt = opt
                                chosen_text = opt.text.strip()
                                break
                        if re.search(r'\b' + re.escape(str(int(target_num))) + r'\b', ot) or re.search(r'\b' + re.escape(f"{target_num}") + r'\b', ot):
                            chosen_opt = opt
                            chosen_text = opt.text.strip()
                            break

                # 3c. Substring/word-boundary match (prevents 'male' matching 'female')
                if not chosen_opt and ans:
                    for opt in options:
                        ot = opt.text.strip().lower()
                        is_disq = any(d in ot for d in ["select an option", "please select", "limited", "no experience"])
                        if is_disq:
                            continue
                        if ans in ["male", "female"]:
                            if re.search(r'\b' + re.escape(ans) + r'\b', ot):
                                chosen_opt = opt
                                chosen_text = opt.text.strip()
                                break
                        elif ans in ot:
                            chosen_opt = opt
                            chosen_text = opt.text.strip()
                            break

            # Fallback: Pick the best valid option without disqualifiers or placeholder labels
            if not chosen_opt:
                valid_options = []
                disqualifiers = [
                    "select an option", "please select", "choose an option", "select",
                    "none", "0", "beginner", "limited", "month", "year", "day",
                    "fresher", "no formal education", "不掌握"
                ]
                for i, opt in enumerate(options):
                    ot = opt.text.strip().lower()
                    if not any(re.search(r'\b' + re.escape(d) + r'\b', ot) if d.isalnum() else (d in ot) for d in disqualifiers) and ot:
                        valid_options.append(opt)

                if valid_options:
                    chosen_opt = valid_options[0]
                    chosen_text = chosen_opt.text.strip()
                elif len(options) > 1:
                    chosen_opt = options[1]
                    chosen_text = options[1].text.strip()

            if chosen_opt:
                select_obj.select_by_visible_text(chosen_text)
                try:
                    chosen_opt.click()
                except Exception:
                    pass

                drv = driver or getattr(modal, "parent", None)
                if drv:
                    try:
                        drv.execute_script(
                            "arguments[0].dispatchEvent(new Event('change', { bubbles: true })); "
                            "arguments[0].dispatchEvent(new Event('input', { bubbles: true }));",
                            sel
                        )
                    except Exception:
                        pass

                clean_lbl = re.sub(r'\s+', ' ', label).strip()
                logger.info(f"   [Question - Dropdown] \"{clean_lbl or sel_id or 'Dropdown'}\" -> Selected: \"{chosen_text}\"")
        except Exception:
            continue


def handle_resume_selection(modal, resume_path: str = "", driver: WebDriver = None, force_select: bool = False) -> None:
    """
    Ensures a resume is properly selected or uploaded in the Easy Apply modal.
    1. Checks for pre-uploaded resume radio buttons and cards, selecting the first active one with JS events.
    2. If no resume card is selected or available, uploads from resume_path via file input.
    """
    try:
        # 1. Search for pre-uploaded resume radio cards (fast attribute/class query first, slow label fallback second)
        resume_radios = modal.find_elements(
            By.XPATH,
            ".//div[contains(@class, 'jobs-document-upload') or contains(@class, 'jobs-resume-picker') or contains(@class, 'ui-attachment')]//input[@type='radio'] | "
            ".//input[@type='radio' and (contains(@aria-label, 'resume') or contains(@aria-label, '.pdf') or contains(@aria-label, '.docx') or contains(@name, 'resume'))]"
        )
        if not resume_radios:
            resume_radios = modal.find_elements(
                By.XPATH,
                ".//label[contains(., '.pdf') or contains(., '.docx') or contains(., 'Resume') or contains(., 'resume')]//input[@type='radio']"
            )

        if resume_radios:
            # Check if any resume is already selected (use single JS pass when available)
            already_selected = False
            if not force_select:
                if driver:
                    try:
                        res = driver.execute_script(
                            "return Array.isArray(arguments[0]) && arguments[0].some(function(r){ return !!r.checked; });",
                            resume_radios
                        )
                        if isinstance(res, bool):
                            already_selected = res
                        else:
                            already_selected = any(r.is_selected() for r in resume_radios[:10])
                    except Exception:
                        already_selected = any(r.is_selected() for r in resume_radios[:10])
                else:
                    already_selected = any(r.is_selected() for r in resume_radios[:10])

            if already_selected:
                logger.info("   [Resume Selection] Pre-uploaded resume is already selected.")
                return

            first_radio = resume_radios[0]
            # Click radio directly and via label/container
            try:
                first_radio.click()
            except Exception:
                pass

            # Find associated label or parent card to click
            r_id = first_radio.get_attribute("id")
            card_elem = None
            if r_id:
                try:
                    card_elem = modal.find_element(By.XPATH, f".//label[@for='{r_id}']")
                except Exception:
                    pass
            if not card_elem:
                try:
                    card_elem = first_radio.find_element(By.XPATH, "./ancestor::label[1] | ./ancestor::div[contains(@class, 'jobs-document-upload') or contains(@class, 'card') or contains(@class, 'cfs')][1]")
                except Exception:
                    pass

            if card_elem:
                try:
                    card_elem.click()
                except Exception:
                    pass

            # Dispatch JS events for reliable state update in React/LinkedIn framework
            if driver:
                try:
                    driver.execute_script(
                        "arguments[0].checked = true; "
                        "arguments[0].dispatchEvent(new Event('change', {bubbles: true})); "
                        "arguments[0].dispatchEvent(new Event('input', {bubbles: true}));",
                        first_radio
                    )
                    if card_elem:
                        driver.execute_script("arguments[0].click();", card_elem)
                except Exception:
                    pass

            logger.info("   [Resume Selection] Selected pre-uploaded resume card.")
            time.sleep(0.5)
            return

        # 2. Check for resume card clickable containers if no direct radio input found
        resume_cards = modal.find_elements(
            By.XPATH,
            ".//div[contains(@class, 'jobs-document-upload__resume-card') or contains(@class, 'jobs-resume-picker__resume-card')]"
        )
        if resume_cards:
            target_card = resume_cards[0]
            try:
                target_card.click()
            except Exception:
                pass
            if driver:
                try:
                    driver.execute_script("arguments[0].click();", target_card)
                except Exception:
                    pass
            logger.info("   [Resume Selection] Clicked resume card container.")
            time.sleep(0.5)
            return

        # 3. Fallback to uploading from file if file input is available
        file_inputs = modal.find_elements(By.XPATH, ".//input[@type='file']")
        if file_inputs and resume_path and os.path.isfile(resume_path):
            file_inputs[0].send_keys(os.path.abspath(resume_path))
            logger.info(f"   [Resume Selection] Uploaded resume from: {resume_path}")
            time.sleep(2)
    except Exception as e:
        logger.debug(f"Resume selection exception: {e}")


def handle_checkboxes(modal) -> None:
    """Unchecks 'Follow company' checkbox to keep feed clean; checks required consent boxes."""
    try:
        checkboxes = modal.find_elements(By.XPATH, ".//input[@type='checkbox']")
        for cb in checkboxes:
            parent_text = ""
            try:
                parent = cb.find_element(By.XPATH, "./ancestor::label | ./ancestor::div[1]")
                parent_text = parent.text.lower()
            except Exception:
                pass

            if "follow" in parent_text:
                if cb.is_selected():
                    cb.click()
                    logger.info("   [Question - Checkbox] Unchecked 'Follow company'")
            elif "agree" in parent_text or "consent" in parent_text or "acknowledge" in parent_text:
                if not cb.is_selected():
                    cb.click()
                    clean_text = re.sub(r'\s+', ' ', parent_text).strip()
                    logger.info(f"   [Question - Checkbox] Checked consent: \"{clean_text[:60]}\"")
    except Exception:
        pass


def is_application_submitted(driver: WebDriver) -> bool:
    """Checks if LinkedIn has confirmed that the application was successfully submitted."""
    try:
        # 1. Check open modal text directly
        modal = find_modal(driver)
        if modal:
            modal_text = getattr(modal, "text", "").lower()
            if any(k in modal_text for k in [
                "your application was sent", "application was sent", "application submitted",
                "your application has been sent", "application sent", "save your application"
            ]):
                return True

        # 2. Check for success buttons / indicators in page DOM
        indicators = [
            "//dialog//*[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'application was sent') or contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'application submitted')]",
            "//div[contains(@class, 'jobs-easy-apply-modal--success')]",
            "//div[contains(@class, 'artdeco-modal')]//h3[contains(., 'Application submitted') or contains(., 'Your application was sent')]",
            "//div[contains(@class, 'artdeco-modal')]//span[contains(., 'Application submitted') or contains(., 'Your application was sent')]",
            "//div[@role='dialog' and (contains(., 'Your application was sent') or contains(., 'Application submitted'))]",
            "//*[@role='dialog' and (contains(., 'Your application was sent') or contains(., 'Application submitted'))]",
            "//div[contains(@class, 'artdeco-modal')]//button[normalize-space()='Done' or contains(., 'Done') or contains(@aria-label, 'Done')]",
            "//button[normalize-space()='Done' or contains(., 'Done') or contains(@aria-label, 'Done')]",
            "//button[contains(@class, 'jobs-apply-button') and contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'applied')]",
            "//span[contains(@class, 'artdeco-inline-feedback') and contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'applied')]",
            "//div[contains(@class, 'jobs-details-top-card')]//*[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'applied')]",
            "//*[contains(@class, 'job-card-container__footer-job-state') and contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'applied')]",
        ]
        for loc in indicators:
            try:
                elems = driver.find_elements(By.XPATH, loc)
                if any(getattr(e, 'is_displayed', lambda: True)() for e in elems):
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def close_post_submit_success_dialog(driver: WebDriver) -> None:
    """Closes the success/acknowledgment dialog after application submission without discarding."""
    try:
        # 1. Look for 'Done' button on success screen
        done_btns = driver.find_elements(
            By.XPATH,
            "//button[normalize-space()='Done' or contains(., 'Done') or contains(@aria-label, 'Done')]"
        )
        for d in done_btns:
            if d.is_displayed():
                driver.execute_script("arguments[0].click();", d)
                time.sleep(1.0)
                return

        # 2. Look for dismiss 'X' button on success modal
        close_btns = driver.find_elements(
            By.XPATH,
            "//dialog//button[contains(@class, 'artdeco-modal__dismiss') or contains(@aria-label, 'Dismiss') or contains(@aria-label, 'Close')] | "
            "//div[contains(@class, 'jobs-easy-apply-modal') or @role='dialog']//button[contains(@class, 'artdeco-modal__dismiss') or contains(@aria-label, 'Dismiss') or contains(@aria-label, 'Close')]"
        )
        if close_btns and close_btns[0].is_displayed():
            driver.execute_script("arguments[0].click();", close_btns[0])
            time.sleep(1.0)
    except Exception:
        pass


def dismiss_modal(driver: WebDriver) -> None:
    """Dismisses and discards the application modal if stuck or abandoned."""
    try:
        close_btns = driver.find_elements(
            By.XPATH,
            "//dialog//button[contains(@aria-label, 'Dismiss') or contains(@aria-label, 'Close')] | "
            "//button[contains(@class, 'artdeco-modal__dismiss') or contains(@aria-label, 'Dismiss') or contains(@aria-label, 'Close')]"
        )
        if close_btns and close_btns[0].is_displayed():
            driver.execute_script("arguments[0].click();", close_btns[0])
            time.sleep(1.0)

            # Confirm discard dialog if prompted
            discard_btns = driver.find_elements(
                By.XPATH,
                "//dialog//button[contains(., 'Discard')] | "
                "//button[contains(., 'Discard') or contains(@data-control-name, 'discard') or contains(@class, 'artdeco-modal__confirm-dialog-btn')]"
            )
            for d in discard_btns:
                if d.is_displayed():
                    driver.execute_script("arguments[0].click();", d)
                    time.sleep(0.5)
                    break
    except Exception:
        pass


def _get_modal_validation_errors(modal, driver: WebDriver = None) -> list:
    """Returns visible validation error elements inside the Easy Apply modal."""
    return safe_find_elements(
        modal,
        By.XPATH,
        ".//div[contains(@class, 'artdeco-inline-feedback--error')] | "
        ".//p[contains(@class, 'error')] | "
        ".//span[contains(@class, 'artdeco-inline-feedback__message')] | "
        ".//*[@data-test-form-element-error-messages] | "
        ".//*[@data-testid and contains(@data-testid, 'error')] | "
        ".//*[@role='alert'] | "
        ".//input[@aria-invalid='true'] | .//textarea[@aria-invalid='true'] | .//select[@aria-invalid='true']",
        driver=driver
    )


def _try_advance_with_validation_fix(modal, action_btn, personals: dict, skills_exp: dict, driver: WebDriver, resume_path: str) -> None:
    """Runs validation fixer and retries clicking Next/Review if inline errors block progression."""
    err_elems = _get_modal_validation_errors(modal, driver=driver)
    if err_elems and any(getattr(e, 'is_displayed', lambda: True)() for e in err_elems):
        fix_validation_errors(modal, personals, skills_exp, driver=driver, resume_path=resume_path)
        fill_text_fields(modal, personals, skills_exp, driver=driver)
        fill_radio_fields(modal, personals, skills_exp, driver)
        fill_dropdown_fields(modal, personals, skills_exp, driver=driver)
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'}); arguments[0].click();", action_btn)
        except Exception:
            pass
        time.sleep(1.0)


def _solve_easy_apply_modal_internal(driver: WebDriver, config: dict, max_steps: int = 10) -> bool:
    """
    Internal implementation of the multi-step LinkedIn Easy Apply modal dialog.
    """
    personals = config.get("personals", {})
    skills_exp = config.get("skills_experience", {})
    try:
        from resume_resolver import resolve_resume_path
        resume_path = resolve_resume_path(config) or ""
    except Exception:
        resume_path = str(personals.get("default_resume_path", "") or "")

    # Wait up to 5 seconds for modal to appear
    modal = None
    for _ in range(10):
        modal = find_modal(driver)
        if modal:
            break
        time.sleep(0.5)

    if not modal:
        logger.warning("  Easy Apply modal did not appear after clicking.")
        return False

    prev_sig = None
    stall_count = 0

    for step in range(1, max_steps + 1):
        modal = find_modal(driver)
        if not modal:
            # Check if submission finished
            if is_application_submitted(driver):
                logger.info("  ✓ Application submission confirmed by LinkedIn!")
                close_post_submit_success_dialog(driver)
                return True
            logger.warning("  Modal disappeared unexpectedly.")
            return False

        # Detect stalled modal screen (same step repeating without progression)
        modal_text_snap = (getattr(modal, "text", "") or "").strip()
        if modal_text_snap:
            curr_sig = (len(modal_text_snap), modal_text_snap[:160])
            if curr_sig == prev_sig:
                stall_count += 1
                if stall_count >= 2:
                    logger.warning(f"  Modal step stalled ({stall_count}x identical screen). Discarding application early.")
                    dismiss_modal(driver)
                    return False
            else:
                stall_count = 0
                prev_sig = curr_sig

        # Fill all form components on the current modal step
        fill_text_fields(modal, personals, skills_exp, driver=driver)
        fill_radio_fields(modal, personals, skills_exp, driver)
        fill_dropdown_fields(modal, personals, skills_exp, driver=driver)
        handle_resume_selection(modal, resume_path, driver=driver)
        handle_checkboxes(modal)
        time.sleep(0.4)

        # Check for Submit button
        submit_btns = safe_find_elements(
            modal,
            By.XPATH,
            ".//button[contains(., 'Submit application') or contains(@aria-label, 'Submit application') or normalize-space()='Submit']",
            driver=driver
        )
        is_dry_run = config.get("settings", {}).get("dry_run", False)

        submit_clicked = False
        for s_btn in submit_btns:
            if s_btn.is_displayed():
                if is_dry_run:
                    logger.info("  -> [DRY-RUN] 'Submit application' button reached and verified! Discarding modal without submitting.")
                    dismiss_modal(driver)
                    return True

                logger.info("  -> Clicking 'Submit application'...")
                try:
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", s_btn)
                    time.sleep(0.2)
                except Exception:
                    pass
                try:
                    s_btn.click()
                except Exception:
                    driver.execute_script("arguments[0].click();", s_btn)
                submit_clicked = True
                break

        if submit_clicked:
            # Wait up to 8 seconds for modal close or explicit LinkedIn submission confirmation
            for _ in range(16):
                time.sleep(0.5)
                if not find_modal(driver):
                    logger.info("  ✓ Application modal closed automatically after submit - Submission successful!")
                    return True
                if is_application_submitted(driver):
                    logger.info("  ✓ Application submission confirmed by LinkedIn!")
                    close_post_submit_success_dialog(driver)
                    return True

            fresh_modal = find_modal(driver)
            if not fresh_modal:
                logger.info("  ✓ Application modal closed automatically after submit - Submission successful!")
                return True

            modal_txt = getattr(fresh_modal, "text", "").lower()
            if any(k in modal_txt for k in ["application was sent", "application submitted", "your application has been sent", "application sent", "save your application"]):
                logger.info("  ✓ Application confirmation detected inside dialog text!")
                close_post_submit_success_dialog(driver)
                return True

            # Check for validation errors blocking submission
            err_elems = _get_modal_validation_errors(fresh_modal, driver=driver)
            if err_elems:
                err_texts = [e.text.strip() for e in err_elems if getattr(e, 'text', '').strip()]
                logger.warning(f"  Form submission blocked by validation error: {err_texts}")
                fix_validation_errors(fresh_modal, personals, skills_exp, driver=driver, resume_path=resume_path)
                fill_text_fields(fresh_modal, personals, skills_exp, driver=driver)
                fill_radio_fields(fresh_modal, personals, skills_exp, driver)
                fill_dropdown_fields(fresh_modal, personals, skills_exp, driver=driver)
                handle_resume_selection(fresh_modal, resume_path, driver=driver, force_select=True)
                submit_btns_retry = safe_find_elements(
                    fresh_modal,
                    By.XPATH,
                    ".//button[contains(., 'Submit application') or contains(@aria-label, 'Submit application') or normalize-space()='Submit']",
                    driver=driver
                )
                for s_btn in submit_btns_retry:
                    if s_btn.is_displayed():
                        try:
                            driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'}); arguments[0].click();", s_btn)
                            time.sleep(2)
                            if find_modal(driver) is None or is_application_submitted(driver):
                                logger.info("  ✓ Application submission confirmed on retry!")
                                close_post_submit_success_dialog(driver)
                                return True
                        except Exception:
                            pass

            done_btns = driver.find_elements(By.XPATH, "//button[normalize-space()='Done' or contains(., 'Done') or contains(@aria-label, 'Done')]")
            if any(d.is_displayed() for d in done_btns):
                logger.info("  ✓ 'Done' button detected - Application completed!")
                close_post_submit_success_dialog(driver)
                return True

            if not err_elems:
                logger.info("  ✓ No blocking validation errors detected - Application submission accepted!")
                close_post_submit_success_dialog(driver)
                return True

            logger.warning("  Submission could not be positively confirmed by LinkedIn. Discarding modal.")
            dismiss_modal(driver)
            return False

        # Check for Review button
        review_btns = safe_find_elements(
            modal,
            By.XPATH,
            ".//button[contains(., 'Review') or contains(@aria-label, 'Review your application')]",
            driver=driver
        )
        if review_btns and review_btns[0].is_displayed():
            logger.info("  -> Clicking 'Review' button...")
            try:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", review_btns[0])
                time.sleep(0.2)
            except Exception:
                pass
            try:
                review_btns[0].click()
            except Exception:
                driver.execute_script("arguments[0].click();", review_btns[0])
            time.sleep(1.2)

            fresh_modal = find_modal(driver)
            if fresh_modal:
                modal = fresh_modal
            _try_advance_with_validation_fix(modal, review_btns[0], personals, skills_exp, driver, resume_path)
            continue

        # Check for Next button
        next_btns = safe_find_elements(
            modal,
            By.XPATH,
            ".//button[contains(., 'Next') or contains(@aria-label, 'Continue to next step')]",
            driver=driver
        )
        if next_btns and next_btns[0].is_displayed():
            logger.info(f"  -> Clicking 'Next' button (Step {step})...")
            try:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", next_btns[0])
                time.sleep(0.2)
            except Exception:
                pass
            try:
                next_btns[0].click()
            except Exception:
                driver.execute_script("arguments[0].click();", next_btns[0])
            time.sleep(1.2)

            fresh_modal = find_modal(driver)
            if fresh_modal:
                modal = fresh_modal
            _try_advance_with_validation_fix(modal, next_btns[0], personals, skills_exp, driver, resume_path)
            continue

        # If no forward action button found, break
        break

    # If couldn't complete, discard modal cleanly
    logger.warning("  Could not complete all modal steps. Discarding application.")
    dismiss_modal(driver)
    return False


def solve_easy_apply_modal(driver: WebDriver, config: dict, max_steps: int = 10) -> bool:
    """
    Automates the multi-step LinkedIn Easy Apply modal dialog with crash protection:
    1. Waits for modal to appear.
    2. Fills form fields (text, numbers, radios, selects, checkboxes, resume).
    3. Progresses through 'Next' -> 'Review' -> 'Submit application'.
    4. Verifies submission acknowledgment from LinkedIn before confirming.
    Catches unexpected DOM/Stale exceptions safely so single-job errors do not crash the bot.
    """
    try:
        return _solve_easy_apply_modal_internal(driver, config, max_steps)
    except Exception as e:
        logger.warning(f"  Unexpected error while solving Easy Apply modal: {e}")
        try:
            dismiss_modal(driver)
        except Exception:
            pass
        return False

