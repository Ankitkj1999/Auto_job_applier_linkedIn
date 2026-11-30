#!/usr/bin/env python3
"""
analyze_skills.py
=================
Generic, reusable skill demand analyzer for Data Engineering job applications & postings.
Scans across LinkedIn and Naukri datasets (applied jobs, external jobs, full descriptions,
historical logs, recruiter leads, and screening questions).

Usage:
    python3 analyze_skills.py
    python3 analyze_skills.py --source all
    python3 analyze_skills.py --source descriptions
    python3 analyze_skills.py --source linkedin
    python3 analyze_skills.py --source naukri
    python3 analyze_skills.py --source qa
    python3 analyze_skills.py --category cloud
    python3 analyze_skills.py --top 10
    python3 analyze_skills.py --save skill_demand_report.md
"""

import os
import sys
import csv
import re
import json
import argparse
from collections import Counter, defaultdict
from datetime import datetime

# ==============================================================================
# TAXONOMY & REGEX DEFINITIONS
# ==============================================================================
SKILL_TAXONOMY = {
    "Programming Languages": {
        "Python": re.compile(r"\bpython\b", re.I),
        "SQL": re.compile(r"\b(sql|plsql|pl/sql|t-sql|tsql|postgresql|postgres|mysql)\b", re.I),
        "Scala": re.compile(r"\bscala\b", re.I),
        "Java": re.compile(r"\b(java|core\s+java)\b", re.I),
        "Bash / Shell": re.compile(r"\b(bash|shell\s+script(ing)?)\b", re.I),
        "Go / Golang": re.compile(r"\b(golang|go\s+language)\b", re.I),
        "R": re.compile(r"\b(r\s+language|r-programming)\b", re.I),
        "C / C++": re.compile(r"\b(c\+\+|cpp)\b", re.I),
    },
    "Cloud Platforms": {
        "AWS": re.compile(r"\b(aws|amazon\s+web\s+services)\b", re.I),
        "Azure": re.compile(r"\b(azure|microsoft\s+azure)\b", re.I),
        "GCP": re.compile(r"\b(gcp|google\s+cloud|google\s+cloud\s+platform)\b", re.I),
    },
    "Warehouses & Analytics Platforms": {
        "Databricks": re.compile(r"\bdatabricks\b", re.I),
        "Snowflake": re.compile(r"\bsnowflake\b", re.I),
        "DBT": re.compile(r"\b(dbt|data\s+build\s+tool)\b", re.I),
        "Microsoft Fabric": re.compile(r"\b(microsoft\s+fabric|fabric)\b", re.I),
        "Google BigQuery": re.compile(r"\b(bigquery|big\s+query)\b", re.I),
        "Amazon Redshift": re.compile(r"\b(redshift|amazon\s+redshift)\b", re.I),
        "Azure Synapse": re.compile(r"\b(synapse|azure\s+synapse)\b", re.I),
    },
    "Big Data & Processing": {
        "PySpark": re.compile(r"\bpyspark\b", re.I),
        "Spark (Apache Spark)": re.compile(r"\b(spark|apache\s+spark)\b", re.I),
        "Pandas": re.compile(r"\bpandas\b", re.I),
        "NumPy": re.compile(r"\bnumpy\b", re.I),
        "Hadoop / Hive": re.compile(r"\b(hadoop|hive|hdfs|mapreduce)\b", re.I),
        "Apache Flink": re.compile(r"\b(flink|apache\s+flink)\b", re.I),
        "Trino / Presto": re.compile(r"\b(trino|presto)\b", re.I),
    },
    "Orchestrations": {
        "Airflow": re.compile(r"\b(airflow|apache\s+airflow)\b", re.I),
        "ADF (Azure Data Factory)": re.compile(r"\b(azure\s+data\s+factory|adf)\b", re.I),
        "Dagster": re.compile(r"\bdagster\b", re.I),
        "Prefect": re.compile(r"\bprefect\b", re.I),
        "Apache NiFi": re.compile(r"\b(nifi|apache\s+nifi)\b", re.I),
        "Control-M": re.compile(r"\bcontrol-m\b", re.I),
        "Luigi": re.compile(r"\bluigi\b", re.I),
        "Oozie": re.compile(r"\boozie\b", re.I),
    },
    "Data Modeling & Architecture": {
        "Data Modeling": re.compile(r"\b(data\s+model(ing|ling)?|dimensional\s+model(ing|ling)?|star\s+schema|snowflake\s+schema|kimball|inmon|3nf|data\s+vault)\b", re.I),
        "Data Warehousing": re.compile(r"\b(data\s+warehous(e|ing)|dwh|edw|data\s+mart(s)?)\b", re.I),
        "Lakehouse Architecture": re.compile(r"\b(lakehouse|data\s+lakehouse|lake\s+house|medallion(\s+architecture)?|bronze\s*(tier|layer)?.*silver.*gold)\b", re.I),
        "Data Lake": re.compile(r"\bdata\s+lake(s)?\b", re.I),
    },
    "Open Table Formats": {
        "Delta Lake": re.compile(r"\b(delta\s+lake|delta\s+table(s)?|delta-lake)\b", re.I),
        "Apache Iceberg": re.compile(r"\b(iceberg|apache\s+iceberg)\b", re.I),
        "Apache Hudi": re.compile(r"\b(hudi|apache\s+hudi)\b", re.I),
    },
    "Streaming & Messaging": {
        "Apache Kafka": re.compile(r"\b(kafka|apache\s+kafka)\b", re.I),
        "AWS Kinesis": re.compile(r"\b(kinesis|aws\s+kinesis)\b", re.I),
        "RabbitMQ": re.compile(r"\brabbitmq\b", re.I),
        "Azure Event Hubs": re.compile(r"\bevent\s+hub(s)?\b", re.I),
        "GCP Pub/Sub": re.compile(r"\b(pub\/?sub|google\s+pubsub)\b", re.I),
        "Spark Streaming": re.compile(r"\b(spark\s+streaming|structured\s+streaming)\b", re.I),
    },
    "BI & Visualization": {
        "Power BI": re.compile(r"\b(power\s+bi|powerbi)\b", re.I),
        "Tableau": re.compile(r"\btableau\b", re.I),
        "Looker": re.compile(r"\blooker\b", re.I),
        "QuickSight": re.compile(r"\bquicksight\b", re.I),
    },
    "DevOps, DataOps & CI/CD": {
        "Git": re.compile(r"\b(git|github|gitlab)\b", re.I),
        "CI/CD": re.compile(r"\b(ci/cd|cicd)\b", re.I),
        "Docker": re.compile(r"\bdocker\b", re.I),
        "Kubernetes": re.compile(r"\b(kubernetes|k8s)\b", re.I),
        "Terraform": re.compile(r"\bterraform\b", re.I),
    }
}


# ==============================================================================
# DATA LOADER & SCANNER
# ==============================================================================
def resolve_file_paths():
    """Finds available job data files across LinkedIn and Naukri directories."""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    parent_dir = os.path.dirname(current_dir)
    naukri_dir = os.path.join(parent_dir, "Auto_job_applier_naukri")

    sources = [
        {
            "name": "LinkedIn Full Job Descriptions",
            "path": os.path.join(current_dir, "all excels", "all_applied_applications_history.csv"),
            "cols": ["Title", "About Job", "Questions Found", "Company"],
            "id_col": "Job ID",
            "platform": "LinkedIn",
            "is_desc": True,
            "type": "job"
        },
        {
            "name": "LinkedIn Applied Jobs",
            "path": os.path.join(current_dir, "applied_jobs.csv"),
            "cols": ["Title", "Job URL", "Company"],
            "id_col": "Job ID",
            "platform": "LinkedIn",
            "is_desc": False,
            "type": "job"
        },
        {
            "name": "LinkedIn External Jobs",
            "path": os.path.join(current_dir, "external_jobs.csv"),
            "cols": ["Title", "Company", "Experience Requirement", "LinkedIn URL", "External Apply URL"],
            "id_col": "Job ID",
            "platform": "LinkedIn",
            "is_desc": False,
            "type": "job"
        },
        {
            "name": "LinkedIn Historical Applications",
            "path": os.path.join(current_dir, "historical_job_applications_all.csv"),
            "cols": ["Title", "Company", "Job URL", "QA"],
            "id_col": "Job URL",
            "platform": "LinkedIn",
            "is_desc": False,
            "type": "job"
        },
        {
            "name": "LinkedIn Recruiter Leads",
            "path": os.path.join(current_dir, "hot_leads.csv"),
            "cols": ["Search Query", "Snippet Preview", "Author"],
            "id_col": "Post URL",
            "platform": "LinkedIn",
            "is_desc": False,
            "type": "lead"
        },
        {
            "name": "LinkedIn Screening QA Bank",
            "path": os.path.join(current_dir, "linkedin_screening_qa_bank.json"),
            "platform": "LinkedIn",
            "type": "qa"
        },
        {
            "name": "Naukri Applied Jobs",
            "path": os.path.join(naukri_dir, "applied_jobs.csv"),
            "cols": ["Title", "Job URL", "Company"],
            "id_col": "Job ID",
            "platform": "Naukri",
            "is_desc": False,
            "type": "job"
        },
        {
            "name": "Naukri External Jobs",
            "path": os.path.join(naukri_dir, "external_jobs.csv"),
            "cols": ["Title", "Company", "Notes", "Direct Apply URL", "Naukri URL"],
            "id_col": "Job ID",
            "platform": "Naukri",
            "is_desc": False,
            "type": "job"
        },
        {
            "name": "Naukri Screening Questions",
            "path": os.path.join(naukri_dir, "screening_questions.json"),
            "platform": "Naukri",
            "type": "qa"
        },
        {
            "name": "Naukri Recruiter Appearances",
            "path": os.path.join(naukri_dir, "search_appearances_keywords.json"),
            "platform": "Naukri",
            "type": "recruiter_searches"
        }
    ]
    return [s for s in sources if os.path.exists(s["path"])]


def load_dataset(sources, source_filter="all"):
    """
    Loads and deduplicates jobs based on source_filter.
    Returns:
        unique_jobs: dict of job_key -> {'platform': str, 'text': str, 'has_desc': bool, 'title': str}
        qa_questions: list of question strings
        recruiter_searches: list of raw search logs
    """
    unique_jobs = {}
    qa_questions = []
    recruiter_searches = []

    for src in sources:
        stype = src["type"]
        splat = src["platform"]
        spath = src["path"]

        # Filter check
        if source_filter == "linkedin" and splat != "LinkedIn":
            continue
        if source_filter == "naukri" and splat != "Naukri":
            continue
        if source_filter == "descriptions" and not src.get("is_desc", False):
            continue
        if source_filter == "qa" and stype != "qa":
            continue

        if stype in ("job", "lead"):
            cols = src["cols"]
            id_col = src["id_col"]
            is_desc = src.get("is_desc", False)
            try:
                with open(spath, "r", encoding="utf-8", errors="ignore") as f:
                    reader = csv.DictReader(f)
                    for r in reader:
                        jid = r.get(id_col, "").strip()
                        if not jid:
                            jid = r.get("Job URL", "") or (r.get("Title", "") + "_" + r.get("Company", ""))
                        if not jid:
                            continue
                        key = (splat, jid)
                        combined_text = " " + " ".join(str(r.get(c, "")) for c in cols) + " "
                        title = r.get("Title", r.get("Search Query", "Unknown"))
                        if key not in unique_jobs:
                            unique_jobs[key] = {
                                "platform": splat,
                                "texts": [combined_text],
                                "has_desc": is_desc,
                                "title": title,
                                "source": src["name"]
                            }
                        else:
                            unique_jobs[key]["texts"].append(combined_text)
                            if is_desc:
                                unique_jobs[key]["has_desc"] = True
            except Exception as e:
                print(f"Warning: Failed to read {spath}: {e}", file=sys.stderr)

        elif stype == "qa":
            try:
                with open(spath, "r", encoding="utf-8", errors="ignore") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        qa_questions.extend(data.keys())
                    elif isinstance(data, list):
                        for item in data:
                            q_text = item.get("question", "")
                            if q_text:
                                qa_questions.append(q_text)
            except Exception as e:
                print(f"Warning: Failed to read QA bank {spath}: {e}", file=sys.stderr)

        elif stype == "recruiter_searches":
            try:
                with open(spath, "r", encoding="utf-8", errors="ignore") as f:
                    data = json.load(f)
                    recruiter_searches.extend(data.get("raw_insights", []))
            except Exception as e:
                print(f"Warning: Failed to read recruiter search insights {spath}: {e}", file=sys.stderr)

    return unique_jobs, qa_questions, recruiter_searches


def analyze_frequencies(unique_jobs, qa_questions, category_filter=None):
    """Computes skill frequency counts across different slices."""
    counts_all = Counter()
    counts_linkedin = Counter()
    counts_naukri = Counter()
    counts_desc = Counter()
    counts_qa = Counter()
    sample_matches = defaultdict(list)

    active_taxonomy = {}
    for cat, skills in SKILL_TAXONOMY.items():
        if category_filter:
            norm_cat = cat.lower().replace(" ", "").replace("&", "")
            norm_fil = category_filter.lower().replace(" ", "").replace("&", "")
            if norm_fil not in norm_cat:
                continue
        active_taxonomy[cat] = skills

    # Analyze Jobs
    for key, job in unique_jobs.items():
        full_text = " ".join(job["texts"])
        plat = job["platform"]
        has_d = job["has_desc"]
        for cat, skills in active_taxonomy.items():
            for sname, rx in skills.items():
                if rx.search(full_text):
                    counts_all[sname] += 1
                    if plat == "LinkedIn":
                        counts_linkedin[sname] += 1
                    elif plat == "Naukri":
                        counts_naukri[sname] += 1
                    if has_d:
                        counts_desc[sname] += 1
                    if len(sample_matches[sname]) < 3:
                        sample_matches[sname].append(job["title"])

    # Analyze QA Questions
    for q in qa_questions:
        for cat, skills in active_taxonomy.items():
            for sname, rx in skills.items():
                if rx.search(q):
                    counts_qa[sname] += 1

    return {
        "active_taxonomy": active_taxonomy,
        "counts_all": counts_all,
        "counts_linkedin": counts_linkedin,
        "counts_naukri": counts_naukri,
        "counts_desc": counts_desc,
        "counts_qa": counts_qa,
        "sample_matches": sample_matches,
        "total_jobs": len(unique_jobs),
        "total_desc": sum(1 for j in unique_jobs.values() if j["has_desc"]),
        "total_qa": len(qa_questions)
    }


# ==============================================================================
# REPORT FORMATTERS
# ==============================================================================
def generate_terminal_report(res, top_n=None, min_count=1, show_examples=False):
    lines = []
    tot = res["total_jobs"]
    tot_desc = res["total_desc"]
    tot_qa = res["total_qa"]

    lines.append("=" * 80)
    lines.append(f"          DATA ENGINEERING SKILL DEMAND & FREQUENCY REPORT")
    lines.append("=" * 80)
    lines.append(f"Analyzed {tot:,} Unique Jobs across LinkedIn & Naukri | {tot_desc} Full Descriptions | {tot_qa:,} Screening Qs")
    lines.append(f"Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("-" * 80)

    # 1. Category-by-Category Breakdown
    for cat, skills in res["active_taxonomy"].items():
        cat_matches = []
        for s in skills:
            c = res["counts_all"][s]
            if c >= min_count:
                cat_matches.append((s, c))
        cat_matches.sort(key=lambda x: -x[1])
        if top_n:
            cat_matches = cat_matches[:top_n]

        lines.append(f"\n📂  {cat.upper()}")
        lines.append(f"  {'Skill':<28} | {'Total':>7} | {'% of Jobs':>9} | {'LinkedIn':>8} | {'Naukri':>7} | {'Full Desc':>9} | {'QA Bank':>7}")
        lines.append("  " + "-" * 88)

        for s, c in cat_matches:
            pct = (c / tot * 100) if tot > 0 else 0
            li_c = res["counts_linkedin"][s]
            nk_c = res["counts_naukri"][s]
            desc_c = res["counts_desc"][s]
            qa_c = res["counts_qa"][s]
            desc_pct = f"{desc_c}/{tot_desc}" if tot_desc > 0 else str(desc_c)

            lines.append(f"  {s:<28} | {c:>7,d} | {pct:>8.1f}% | {li_c:>8,d} | {nk_c:>7,d} | {desc_pct:>9} | {qa_c:>7,d}")
            if show_examples and res["sample_matches"][s]:
                exs = " / ".join(res["sample_matches"][s][:2])
                lines.append(f"    └─ e.g.: {exs[:75]}")

    # 2. Overall Grand Top 25 Ranking
    lines.append("\n" + "=" * 80)
    lines.append("🏆  OVERALL TOP 25 SKILLS ACROSS ALL POSTINGS")
    lines.append("=" * 80)
    lines.append(f"  {'Rank':<4} {'Skill':<28} | {'Appearances':>11} | {'Frequency':>10} | {'Visual Bar'}")
    lines.append("  " + "-" * 75)

    sorted_all = res["counts_all"].most_common(25)
    max_c = sorted_all[0][1] if sorted_all else 1

    for rank, (s, c) in enumerate(sorted_all, 1):
        pct = (c / tot * 100) if tot > 0 else 0
        bar_len = int((c / max_c) * 25)
        bar = "█" * bar_len
        lines.append(f"  #{rank:<3} {s:<28} | {c:>11,d} | {pct:>9.1f}% | {bar}")

    lines.append("\n" + "=" * 80)
    return "\n".join(lines)


def generate_markdown_report(res, top_n=None, min_count=1):
    tot = res["total_jobs"]
    tot_desc = res["total_desc"]
    tot_qa = res["total_qa"]

    md = []
    md.append(f"# Data Engineering Skill Demand & Frequency Analysis\n")
    md.append(f"> **Dataset Coverage:** `{tot:,}` unique jobs (LinkedIn & Naukri), `{tot_desc}` full job descriptions, `{tot_qa:,}` recruiter screening questions.")
    md.append(f"> **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    # Top 20 Grand Table
    md.append("## 🏆 Overall Top 20 Most Demanded Skills\n")
    md.append("| Rank | Skill | Total Appearances | % of All Jobs | Full Desc (N=70) | Screening QA |")
    md.append("|:---:|:---|:---:|:---:|:---:|:---:|")

    for rank, (s, c) in enumerate(res["counts_all"].most_common(20), 1):
        pct = (c / tot * 100) if tot > 0 else 0
        desc_c = res["counts_desc"][s]
        qa_c = res["counts_qa"][s]
        desc_pct = f"{desc_c} ({desc_c/tot_desc*100:.1f}%)" if tot_desc > 0 else str(desc_c)
        md.append(f"| #{rank} | **{s}** | {c:,} | {pct:.1f}% | {desc_pct} | {qa_c:,} |")

    md.append("\n## 📊 Breakdown by Technology Category\n")
    for cat, skills in res["active_taxonomy"].items():
        cat_matches = [(s, res["counts_all"][s]) for s in skills if res["counts_all"][s] >= min_count]
        cat_matches.sort(key=lambda x: -x[1])
        if top_n:
            cat_matches = cat_matches[:top_n]

        md.append(f"### {cat}\n")
        md.append("| Skill | Total Appearances | Overall Share | LinkedIn | Naukri | Full Job Descs | Screening QA |")
        md.append("|:---|:---:|:---:|:---:|:---:|:---:|:---:|")
        for s, c in cat_matches:
            pct = (c / tot * 100) if tot > 0 else 0
            li_c = res["counts_linkedin"][s]
            nk_c = res["counts_naukri"][s]
            desc_c = res["counts_desc"][s]
            qa_c = res["counts_qa"][s]
            desc_str = f"{desc_c} ({desc_c/tot_desc*100:.1f}%)" if tot_desc > 0 else str(desc_c)
            md.append(f"| **{s}** | {c:,} | {pct:.1f}% | {li_c:,} | {nk_c:,} | {desc_str} | {qa_c:,} |")
        md.append("")

    return "\n".join(md)


# ==============================================================================
# MAIN CLI ENTRYPOINT
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description="Data Engineering Job Market Skill Demand Analyzer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python3 analyze_skills.py
    python3 analyze_skills.py --source descriptions
    python3 analyze_skills.py --source linkedin
    python3 analyze_skills.py --category cloud
    python3 analyze_skills.py --format markdown --save skill_report.md
        """
    )
    parser.add_argument("--source", choices=["all", "linkedin", "naukri", "descriptions", "qa"], default="all",
                        help="Data source scope (default: all)")
    parser.add_argument("--category", type=str, default=None,
                        help="Filter to a specific skill category (e.g. programming, cloud, orchestration, warehouses)")
    parser.add_argument("--top", type=int, default=None,
                        help="Limit output to Top N skills per category")
    parser.add_argument("--min-count", type=int, default=1,
                        help="Minimum occurrences required to display a skill (default: 1)")
    parser.add_argument("--format", choices=["table", "markdown", "json"], default="table",
                        help="Output format (default: table)")
    parser.add_argument("--save", type=str, default=None,
                        help="File path to save the output report")
    parser.add_argument("--examples", action="store_true",
                        help="Display sample job titles matching each skill")

    args = parser.parse_args()

    # Discover and load files
    sources = resolve_file_paths()
    if not sources:
        print("Error: No data files found! Please check working directory.", file=sys.stderr)
        sys.exit(1)

    unique_jobs, qa_questions, recruiter_searches = load_dataset(sources, source_filter=args.source)
    res = analyze_frequencies(unique_jobs, qa_questions, category_filter=args.category)

    # Format output
    if args.format == "table":
        output = generate_terminal_report(res, top_n=args.top, min_count=args.min_count, show_examples=args.examples)
    elif args.format == "markdown":
        output = generate_markdown_report(res, top_n=args.top, min_count=args.min_count)
    elif args.format == "json":
        json_data = {
            "meta": {
                "generated_at": datetime.now().isoformat(),
                "total_unique_jobs": res["total_jobs"],
                "total_full_descriptions": res["total_desc"],
                "total_screening_questions": res["total_qa"],
            },
            "top_overall": [{"skill": s, "count": c} for s, c in res["counts_all"].most_common(50)],
            "by_category": {
                cat: [{"skill": s, "count": res["counts_all"][s], "linkedin": res["counts_linkedin"][s], "naukri": res["counts_naukri"][s], "desc": res["counts_desc"][s]}
                      for s in skills if res["counts_all"][s] >= args.min_count]
                for cat, skills in res["active_taxonomy"].items()
            }
        }
        output = json.dumps(json_data, indent=2)

    print(output)

    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            f.write(output)
        print(f"\n[✓] Saved analysis to: {args.save}")


if __name__ == "__main__":
    main()
