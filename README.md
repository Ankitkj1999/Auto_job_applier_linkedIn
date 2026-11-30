# LinkedIn Auto Job Applier & Career Suite

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/downloads/)

An automated job application and career intelligence assistant for **LinkedIn** built to run locally on your machine using your own Chrome profile. It searches targeted roles across locations, automates multi-step **Easy Apply** applications with screening-question resolution, tracks external career portal jobs, builds a local DuckDB recruiter CRM, and generates a standalone career analytics dashboard.

> **Privacy First:** Everything runs locally. Your personal config (`config.json`), resume PDF, logs, and CSV/DuckDB history are git-ignored and never leave your machine.

---

## Key Capabilities

1. **Multi-Stage Easy Apply Automation (`--mode apply`)**
   - Searches your target roles and locations in stages (Primary Hubs → Secondary Hubs → Broad Region → Extended Freshness → Remote).
   - Filters titles with configurable `title_mandatory_words`, `title_bad_words`, and experience bounds (`min_experience`, `max_experience`, `max_experience_stretch`).
   - Automatically fills multi-step Easy Apply forms (text/numeric inputs, radio buttons, dropdowns, date pickers, and validation self-correction).
   - Logs applications to `applied_jobs.csv` and tracks failed/stalled modals in `failed_jobs.csv` with an automatic 7-day cooldown.

2. **Portable Resume Auto-Detection**
   - Drop your `.pdf` resume into the project root or a `resumes/` folder.
   - `resume_resolver.py` auto-detects it even if `personals.default_resume_path` in `config.json` is left blank.

3. **External Job Tracker (`external_jobs.csv`)**
   - When a matching job requires applying on an external ATS/company portal instead of Easy Apply, it extracts the external link, scores priority by company tier + skills + location, and saves it to `external_jobs.csv`.

4. **Recruiter Lead Miner & Network CRM (`--mode lead-miner`, `--mode crm-stats`)**
   - Extracts hiring posts with recruiter contact details (emails/ATS links) and stores discovered hirers in embedded DuckDB (`network_crm.duckdb`).
   - Supports optional post engagement (`--mode engage-posts`), AI-assisted technical comments (`--mode tech-comment --preview` / `--live`), and stale invitation cleanup (`--mode withdraw-invites`).

5. **Career & Skills Intelligence Dashboard (`--mode insights`, `--mode dashboard`)**
   - Builds a zero-dependency interactive HTML dashboard (`insights.html`) powered by DuckDB (`analytics_db.py`, `insights_generator.py`).
   - Supports CLI querying via `python query_insights.py --summary`, `--skills`, `--compare`, or `--sql`.

6. **Persistent Chrome Profile & Safety Guardrails**
   - Stores your browser session in `~/.auto-job-apply-profile`. Sign in manually once and stay logged in across runs.
   - Includes single-instance locking (`.bot.lock`), dry-run simulation (`"dry_run": true` in `config.json`), and daily caps.

---

## Prerequisites

- **OS:** Linux or macOS (WSL works on Windows)
- **Python:** 3.10+ (`python3-venv` installed)
- **Browser:** Google Chrome

---

## Quick Start (3 Steps)

### 1. Clone & Add Your Resume
```bash
git clone <your-repo-url>
cd Auto_job_applier_linkedIn
cp /path/to/your_resume.pdf ./My_Resume.pdf
```

### 2. Run the Launcher (First-Time Setup Wizard)
```bash
./start.sh
```
On your first run, `./start.sh`:
1. Creates `.venv` and installs dependencies from `requirements.txt`.
2. Launches the interactive setup wizard (`setup_wizard.py`) to generate your personal `config.json` from `config.example.json`.

Or copy and edit manually if you prefer:
```bash
cp config.example.json config.json
```

### 3. Sign In Once & Run
On the first browser launch, sign in to LinkedIn inside the Chrome window that opens. Your session stays cached in `~/.auto-job-apply-profile` for future runs.

> **Tip — Test safely first:** Set `"dry_run": true` under `"settings"` in `config.json` (or run `./start.sh apply --max-apps 2`) to walk through Easy Apply forms without actually submitting.

---

## Common Usage

```bash
# Interactive menu
./start.sh

# Auto-apply to Easy Apply jobs
./start.sh apply

# Auto-apply headlessly with a custom cap
./start.sh apply --headless --max-apps 10

# Like hiring posts / mine recruiter leads
./start.sh engage-posts
./start.sh lead-miner

# Preview AI tech comments safely (no posting)
./start.sh tech-comment --preview

# View CRM stats or Career Insights dashboard (no browser needed)
./start.sh crm-stats
./start.sh insights
./start.sh dashboard
```

---

## Configuration (`config.json`)

| Section | Purpose |
|---|---|
| `personals` | Name, email, phone, city/country, YOE, notice period, CTC, education, resume path |
| `search` | `search_terms`, `locations`, `fallback_locations`, `title_mandatory_words`, `title_bad_words`, daily quota |
| `skills_experience` | Skill-to-years mapping used to answer screening questions |
| `settings` | `chrome_profile_dir`, `headless`, `dry_run`, pause intervals |
| `external_jobs` | Tier 1 / Tier 2 company lists and priority skills for external ATS scoring |
| `engagement` / `tech_engagement` / `recruiter_lead_miner` | Queries, caps, and preview flags for optional networking modes |

See [`config.example.json`](config.example.json) for the full schema and defaults.

---

## Running Tests

```bash
.venv/bin/python -m pytest
```

---

## Disclaimer & License

**Disclaimer:** This tool runs locally on your machine using your own LinkedIn account and is provided as-is with no warranty. You are responsible for configuring sensible rate limits and complying with LinkedIn's terms of service.

Licensed under the **MIT License** — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE) for attribution and relicensing history (originally forked from [GodsScion/Auto_job_applier_linkedIn](https://github.com/GodsScion/Auto_job_applier_linkedIn)).
