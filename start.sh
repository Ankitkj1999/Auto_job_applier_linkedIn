#!/usr/bin/env bash
#
# LinkedIn Automation & Engagement Suite Launcher
#
# Usage:
#   ./start.sh                  # Interactive mode selector
#   ./start.sh 1                # Run Full Daily Suite (Apply -> Likes -> Tech Comments [Live] -> Lead Miner)
#   ./start.sh 2                # Run Auto Job Applier (Easy Apply)
#   ./start.sh 3                # Run Post Engager / Likes
#   ./start.sh 4                # Run Tech Comments (AI)
#   ./start.sh 5                # Run Safe CRM Network Re-Touch (Zero-search)
#   ./start.sh 6                # View CRM Analytics (DuckDB)
#   ./start.sh 7                # Recruiter Lead Miner (Direct 1-Click: DE Contacts - No Profile Visits)
#   ./start.sh 8                # Clean Stale Invites
#   ./start.sh 9                # Career & Skills Insights Dashboard
#   ./start.sh apply            # Direct mode argument
#   ./start.sh engage-posts     # Direct mode argument
#   ./start.sh tech-comment     # Direct mode argument
#   ./start.sh crm-touch        # Direct mode argument
#   ./start.sh crm-stats        # Direct mode argument
#   ./start.sh all              # Direct mode argument
#   ./start.sh sequence         # Direct mode argument (One by One)
#   ./start.sh --headless       # Pass custom flags directly

# Move into the project folder
cd "$(dirname "$0")" || exit 1

# Check if automated headless run is on pause for safety cooldown
if [ -f ".pause" ] && [[ " $* " =~ " --headless " ]]; then
    echo "========================================================================"
    echo "  [PAUSED] LinkedIn Bot automation is currently PAUSED (.pause active)"
    echo "  Account safety cooldown in progress. Exiting scheduled run cleanly."
    echo "========================================================================"
    exit 0
fi

# Grant local user access to display server if running in X11/Xwayland
command -v xhost >/dev/null 2>&1 && xhost +si:localuser:"$USER" >/dev/null 2>&1 || true

# 1) Make sure Python 3 is installed.
if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 was not found on this computer."
    echo "Please install it (e.g. 'sudo apt install python3 python3-venv') and run this again."
    exit 1
fi

VENV_PY=".venv/bin/python"

# 2) Create a private Python environment if missing
if [ ! -x "$VENV_PY" ]; then
    echo "Setting up Python virtual environment (one time only)..."
    python3 -m venv .venv || { echo "Could not create Python environment. You may need 'python3-venv'."; exit 1; }
fi

# 3) Install required packages if needed
if [ ! -f ".venv/.deps_installed" ]; then
    echo "Installing required packages..."
    "$VENV_PY" -m pip install --quiet --upgrade pip
    "$VENV_PY" -m pip install --quiet -r requirements.txt || { echo "Could not install required packages."; exit 1; }
    touch ".venv/.deps_installed"
fi

# 4) First-run config.json bootstrap / interactive setup wizard
if [ ! -f "config.json" ]; then
    if [ ! -f "config.example.json" ]; then
        echo "Error: Neither 'config.json' nor 'config.example.json' was found."
        exit 1
    fi

    if [[ " $* " =~ " --headless " ]] || [ ! -t 0 ]; then
        cp config.example.json config.json
        echo "Notice: 'config.json' not found. Created template from 'config.example.json'."
        echo "Please edit 'config.json' with your personal details and target roles before running."
        exit 0
    fi

    echo "Notice: 'config.json' not found (first-time setup)."
    read -rp "Run interactive setup wizard now? [Y/n]: " run_wizard
    if [[ -z "$run_wizard" || "${run_wizard,,}" == "y" || "${run_wizard,,}" == "yes" ]]; then
        "$VENV_PY" setup_wizard.py || exit 1
    else
        cp config.example.json config.json
        echo "✓ Created 'config.json' from 'config.example.json'. Edit it before running again."
        exit 0
    fi
fi

# Colors for terminal styling
CYAN='\033[0;36m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
PURPLE='\033[0;35m'
BOLD='\033[1m'
NC='\033[0m' # No Color

# Sequential runner: runs each mode one by one with clean sessions and pause
run_sequential_all() {
    echo -e "${YELLOW}========================================================================${NC}"
    echo -e "${BOLD}${YELLOW}   LINKEDIN BOT: FULL AUTOMATION PIPELINE (CLEAN SEQUENTIAL SESSIONS)   ${NC}"
    echo -e "${YELLOW}========================================================================${NC}"
    echo -e "Each task executes in its own isolated browser session to prevent memory leaks,"
    echo -e "ensure independent error handling, and safely persist progress after each step."
    echo ""

    local modes=(
        "apply|${GREEN}==> [1/4] Starting Auto Job Applier (Easy Apply)...${NC}"
        "engage-posts|${CYAN}==> [2/4] Starting Post Engager (Auto-Like Hiring Posts)...${NC}"
        "tech-comment|${BLUE}==> [3/4] Starting Tech Post Engagement & AI Micro-Insights (LIVE)...${NC}"
        "lead-miner|${YELLOW}==> [4/4] Starting Recruiter Lead Miner (Emails, Phones & ATS Links - No Profile Visits)...${NC}"
    )

    local total=${#modes[@]}
    local step=0
    local failed_modes=()

    for item in "${modes[@]}"; do
        step=$((step + 1))
        local mode="${item%%|*}"
        local msg="${item#*|}"

        echo ""
        echo -e "${YELLOW}------------------------------------------------------------------------${NC}"
        echo -e "$msg"
        echo -e "${YELLOW}------------------------------------------------------------------------${NC}"

        if [ "$mode" = "tech-comment" ]; then
            if [[ " $* " =~ " --preview " ]]; then
                "$VENV_PY" main.py --mode "$mode" "$@"
            else
                "$VENV_PY" main.py --mode "$mode" --live "$@"
            fi
        elif [ "$mode" = "lead-miner" ]; then
            # Fast daily pass: 2 pages/query, read-only post extraction (no profile visits)
            "$VENV_PY" main.py --mode "$mode" --no-auto-connect --max-pages 2 --no-withdraw "$@"
        else
            "$VENV_PY" main.py --mode "$mode" "$@"
        fi
        local status=$?

        if [ "$status" -eq 130 ]; then
            echo -e "\n${YELLOW}[!] Sequential run cancelled by user (Ctrl+C). Halting remaining pipeline.${NC}"
            return 130
        elif [ "$status" -ne 0 ]; then
            echo -e "${YELLOW}[!] Mode '$mode' exited with code $status.${NC}"
            failed_modes+=("$mode")
        else
            echo -e "${GREEN}[✓] Step $step/$total ($mode) completed successfully.${NC}"
        fi

        if [ "$step" -lt "$total" ]; then
            echo -e "${CYAN}Cooling down 5 seconds before starting next mode...${NC}"
            sleep 5
        fi
    done

    echo ""
    if [ ${#failed_modes[@]} -gt 0 ]; then
        echo -e "${YELLOW}========================================================================${NC}"
        echo -e "${BOLD}${YELLOW}   ⚠️ SEQUENTIAL PIPELINE COMPLETED WITH ISSUES                        ${NC}"
        echo -e "${YELLOW}========================================================================${NC}"
        echo -e "${YELLOW}The following mode(s) failed or exited prematurely:${NC} ${failed_modes[*]}"
        echo -e "Check ${BOLD}linkedin_bot.log${NC} for exact errors."
    else
        echo -e "${GREEN}========================================================================${NC}"
        echo -e "${BOLD}${GREEN}   ✓ ALL MODES FINISHED IN SEQUENCE!                                    ${NC}"
        echo -e "${GREEN}========================================================================${NC}"
    fi
}

# Direct argument routing
if [ "$#" -gt 0 ]; then
    case "$1" in
        1|all|full|seq|sequence|sequential|one-by-one)
            shift
            run_sequential_all "$@"
            exit $?
            ;;
        2|apply)
            shift
            echo -e "${GREEN}==> Launching LinkedIn Easy Apply Bot...${NC}"
            exec "$VENV_PY" main.py --mode apply "$@"
            ;;
        3|engage|engage-posts|likes)
            shift
            echo -e "${CYAN}==> Launching LinkedIn Post Engagement / Auto-Liker...${NC}"
            exec "$VENV_PY" main.py --mode engage-posts "$@"
            ;;
        4|comment|comments|tech-comment)
            shift
            echo -e "${BLUE}==> Launching LinkedIn Tech Comments & Micro-Insights...${NC}"
            exec "$VENV_PY" main.py --mode tech-comment "$@"
            ;;
        5|touch|crm-touch|re-touch|crm|visit|visit-profiles|recruiters)
            shift
            echo -e "${PURPLE}==> Launching Safe Zero-Search CRM Network Re-Touch...${NC}"
            exec "$VENV_PY" main.py --mode crm-touch "$@"
            ;;
        6|stats|crm-stats|metrics)
            shift
            echo -e "${CYAN}==> Master LinkedIn Network CRM Metrics...${NC}"
            exec "$VENV_PY" main.py --mode crm-stats "$@"
            ;;
        7|lead-miner|recruiter-leads|miner|leads)
            shift
            echo -e "${YELLOW}==> Launching Recruiter Lead Miner (Post Contact Extraction Only)...${NC}"
            exec "$VENV_PY" main.py --mode lead-miner --no-auto-connect --no-withdraw "$@"
            ;;
        8|withdraw|clean-invites|withdraw-invites)
            shift
            echo -e "${YELLOW}==> Launching Automated Stale Invitation Hygiene...${NC}"
            exec "$VENV_PY" main.py --mode withdraw-invites "$@"
            ;;
        9|insights|skills|dashboard|query)
            shift
            echo -e "${CYAN}==> Launching Unified Career Intelligence & Skill Insights Engine...${NC}"
            exec "$VENV_PY" main.py --mode insights "$@"
            ;;
        10|connect|connect-leads|send-invites|invites)
            shift
            echo -e "${GREEN}==> Launching Smart Recruiter Connection Campaign (Weekly Limit Optimizer)...${NC}"
            exec "$VENV_PY" main.py --mode connect-leads "$@"
            ;;
        *)
            # Pass all arguments straight to main.py
            exec "$VENV_PY" main.py "$@"
            ;;
    esac
fi

# Interactive Menu
clear 2>/dev/null || true
echo -e "${CYAN}========================================================================${NC}"
echo -e "${BOLD}${BLUE}              LINKEDIN AUTOMATION & ENGAGEMENT SUITE                   ${NC}"
echo -e "${CYAN}========================================================================${NC}"
echo -e "  Select an operation mode:"
echo ""
echo -e "  ${YELLOW}[1] Full Daily Suite${NC}      (Apply -> Likes -> Tech Comments [Live] -> Lead Miner) [No Profile Visits]"
echo -e "  ${GREEN}[2] Auto Job Applier${NC}      (Easy Apply for your target jobs)"
echo -e "  ${CYAN}[3] Post Engager (Likes)${NC}  (Auto-like hiring announcements & capture leads)"
echo -e "  ${BLUE}[4] Tech Comments (AI)${NC}    (High-signal micro-insights on technical posts)"
echo -e "  ${PURPLE}[5] CRM Network Touch${NC}     (Zero-search keep-alive for connections & recruiters)"
echo -e "  ${CYAN}[6] View CRM Analytics${NC}    (Instant DuckDB network stats — no browser)"
echo -e "  ${YELLOW}[7] Recruiter Lead Miner${NC}  (Direct 1-Click: DE emails/phones/links - No Profile Visits)"
echo -e "  ${PURPLE}[8] Clean Stale Invites${NC}   (Auto-withdraw pending invites >= 21 days for account hygiene)"
echo -e "  ${GREEN}[9] Career & Skills Insights${NC} (Cross-Platform DuckDB Analytics Dashboard & Query)"
echo -e "  ${GREEN}[10] Connect Recruiter Leads${NC} (Smart Connection Campaign: Maximize Weekly Quota safely)"
echo ""
echo -e "  ${BOLD}[c] Custom Arguments${NC}      (Run main.py with custom CLI flags)"
echo -e "  ${BOLD}[q] Quit${NC}"
echo -e "${CYAN}========================================================================${NC}"
read -rp "Enter selection [1-10, c, q] (Default: 1): " choice
echo ""

case "${choice,,}" in
    9|"insights"|"skills"|"dashboard"|"query")
        echo -e "${CYAN}==> Launching Unified Career Intelligence & Skill Insights Engine...${NC}"
        "$VENV_PY" main.py --mode insights
        ;;
    10|"connect"|"connect-leads"|"send-invites"|"invites")
        echo -e "${GREEN}==> Starting Smart Recruiter Connection Campaign (Weekly Limit Optimizer)...${NC}"
        "$VENV_PY" main.py --mode connect-leads
        ;;
    2|"apply")
        echo -e "${GREEN}==> Starting LinkedIn Job Applier (Easy Apply)...${NC}"
        "$VENV_PY" main.py --mode apply
        ;;
    3|"engage"|"engage-posts"|"likes")
        echo -e "${CYAN}==> Starting Post Engager (Auto-Like Hiring Posts)...${NC}"
        "$VENV_PY" main.py --mode engage-posts
        ;;
    4|"comment"|"comments"|"tech-comment")
        echo -e "${BLUE}Select Tech Comment Mode:${NC}"
        echo -e "  [1] Preview Mode (Safe - inspect drafted comments without posting)"
        echo -e "  [2] Live Mode (Post up to 3 comments to LinkedIn)"
        read -rp "Choice [1-2] (Default: 1): " comment_choice
        if [ "$comment_choice" = "2" ] || [ "${comment_choice,,}" = "live" ]; then
            echo -e "${BLUE}==> Starting Tech Post Engager in LIVE Mode...${NC}"
            "$VENV_PY" main.py --mode tech-comment --live
        else
            echo -e "${BLUE}==> Starting Tech Post Engager in PREVIEW Mode...${NC}"
            "$VENV_PY" main.py --mode tech-comment --preview
        fi
        ;;
    5|"touch"|"crm-touch"|"crm"|"visit"|"visit-profiles")
        echo -e "${PURPLE}==> Starting Safe CRM Network Re-Touch...${NC}"
        "$VENV_PY" main.py --mode crm-touch
        ;;
    6|"stats"|"crm-stats"|"metrics")
        "$VENV_PY" main.py --mode crm-stats
        ;;
    7|"lead-miner"|"recruiter-leads"|"miner"|"leads")
        echo -e "${YELLOW}==> Starting Recruiter Lead Miner (Post Contact Extraction Only)...${NC}"
        "$VENV_PY" main.py --mode lead-miner --no-auto-connect --no-withdraw
        ;;
    8|"withdraw"|"clean-invites"|"withdraw-invites")
        echo -e "${PURPLE}==> Starting Automated Stale Invitation Hygiene (Threshold: 21 days)...${NC}"
        "$VENV_PY" main.py --mode withdraw-invites
        ;;
    c|"custom")
        read -rp "Enter extra arguments for main.py (e.g. --mode apply --freshness past-24h): " custom_args
        # shellcheck disable=SC2086
        "$VENV_PY" main.py $custom_args
        ;;
    q|"quit"|"exit")
        echo "Exiting."
        exit 0
        ;;
    1|""|"all"|"full"|"seq")
        run_sequential_all
        ;;
    *)
        echo -e "${YELLOW}Unrecognized option '$choice'. Defaulting to Full Daily Suite...${NC}"
        run_sequential_all
        ;;
esac
