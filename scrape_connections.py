#!/usr/bin/env python3
"""
LinkedIn Connections Scraper
Navigates to https://www.linkedin.com/mynetwork/invite-connect/connections/,
smoothly scrolls down in organic human fashion, dynamically extracts all connections
(Name, Title/Headline, Connected On, Profile URL, Slug), and continuously saves them to
my_connections.csv without DOM bloat or memory leak.
"""

import os
import sys
import csv
import time
import json
import random
import logging
import asyncio
import urllib.request
import websockets

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("ConnectionsScraper")

DEVTOOLS_PORT = 46713
CONNECTIONS_URL = "https://www.linkedin.com/mynetwork/invite-connect/connections/"
OUTPUT_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "my_connections.csv")


def get_existing_slugs(csv_path: str) -> set:
    """Loads already scraped profile slugs to support safe pause & resume."""
    slugs = set()
    if os.path.isfile(csv_path):
        try:
            with open(csv_path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    s = (row.get("Slug") or "").strip().lower()
                    if s:
                        slugs.add(s)
        except Exception as e:
            logger.warning(f"Error reading existing CSV: {e}")
    return slugs


def init_csv(csv_path: str):
    """Initializes the CSV with headers if it does not already exist."""
    if not os.path.isfile(csv_path):
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Name", "Title", "Connected On", "Profile URL", "Slug"])


def append_connections_to_csv(csv_path: str, records: list):
    """Atomically appends newly discovered connections to the CSV."""
    if not records:
        return
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        for r in records:
            writer.writerow([
                r.get("name", ""),
                r.get("headline", ""),
                r.get("connected_on", ""),
                r.get("url", ""),
                r.get("slug", "")
            ])


def open_devtools_tab(url: str) -> tuple[str, str]:
    """Opens a new tab via DevTools HTTP interface and returns (tab_id, ws_debugger_url)."""
    create_url = f"http://localhost:{DEVTOOLS_PORT}/json/new?{url}"
    req = urllib.request.Request(create_url, method="PUT")
    with urllib.request.urlopen(req) as resp:
        tab_data = json.loads(resp.read().decode())
        return tab_data["id"], tab_data["webSocketDebuggerUrl"]


def close_devtools_tab(tab_id: str):
    """Closes the tab via DevTools HTTP interface."""
    close_url = f"http://localhost:{DEVTOOLS_PORT}/json/close/{tab_id}"
    req = urllib.request.Request(close_url, method="PUT")
    try:
        with urllib.request.urlopen(req) as resp:
            resp.read()
    except Exception as e:
        logger.debug(f"Error closing tab {tab_id}: {e}")


async def cdp_eval(ws, expression: str, req_id: int) -> dict:
    """Executes a JavaScript expression via Chrome DevTools Protocol and returns the result value."""
    payload = {
        "id": req_id,
        "method": "Runtime.evaluate",
        "params": {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": True
        }
    }
    await ws.send(json.dumps(payload))
    while True:
        raw = await ws.recv()
        msg = json.loads(raw)
        if msg.get("id") == req_id:
            res = msg.get("result", {})
            if "exceptionDetails" in res:
                logger.error(f"JS Exception: {res['exceptionDetails']}")
                return None
            return res.get("result", {}).get("value")


EXTRACT_CONNECTIONS_JS = """
(() => {
    const listContainer = document.getElementById("ConnectionsPage_ConnectionsList") || document.body;
    const links = Array.from(listContainer.querySelectorAll("a[href*='/in/']"));
    const results = [];
    const seen = new Set();
    const excludeSlugs = new Set(["feed", "me", "mynetwork", "jobs", "messaging", "notifications"]);

    for (let l of links) {
        const href = l.href || "";
        const m = href.match(/linkedin\\.com\\/in\\/([^/?#]+)/);
        if (!m) continue;
        const slug = m[1].toLowerCase();
        if (excludeSlugs.has(slug) || seen.has(slug)) continue;

        let card = l.closest("div[class*='gfl']") || l.parentElement;
        while (card && card.id !== "ConnectionsPage_ConnectionsList" && card !== document.body) {
            if (card.innerText && card.innerText.includes("Connected on")) break;
            card = card.parentElement;
        }

        const text = (card || l).innerText || "";
        const lines = text.split("\\n").map(s => s.trim()).filter(Boolean);

        let name = lines[0] || "";
        let headline = "";
        let connectedOn = "";

        for (let i = 1; i < lines.length; i++) {
            const line = lines[i];
            if (line.toLowerCase().startsWith("connected on")) {
                connectedOn = line;
            } else if (!["message", "connect", "following", "endorse", "more"].includes(line.toLowerCase()) && !headline) {
                headline = line;
            }
        }

        name = name.replace(/\\s*•\\s*(1st|2nd|3rd\\+?).*$/i, "").trim();

        seen.add(slug);
        results.push({
            slug: slug,
            name: name,
            headline: headline,
            connected_on: connectedOn,
            url: "https://www.linkedin.com/in/" + slug + "/"
        });
    }
    return results;
})()
"""

SCROLL_WORKSPACE_JS = """
(() => {
    const ws = document.getElementById("workspace") || document.scrollingElement || window;
    const prevScrollTop = ws.scrollTop || window.pageYOffset || 0;
    const prevScrollHeight = ws.scrollHeight || document.body.scrollHeight || 0;
    
    // Smooth natural scroll increment
    const scrollDelta = Math.floor(Math.random() * (1600 - 1100 + 1)) + 1100;
    if (ws.scrollBy) {
        ws.scrollBy({top: scrollDelta, behavior: "smooth"});
    } else {
        window.scrollBy({top: scrollDelta, behavior: "smooth"});
    }

    return {
        prevScrollTop: prevScrollTop,
        newScrollTop: ws.scrollTop || window.pageYOffset || 0,
        scrollHeight: prevScrollHeight
    };
})()
"""

TOTAL_CONNECTIONS_COUNT_JS = """
(() => {
    const text = document.body.innerText;
    const m = text.match(/([\\d,]+)\\s+connections/i);
    return m ? parseInt(m[1].replace(/,/g, ''), 10) : 0;
})()
"""


async def run_scraper(target_total: int = 5828):
    init_csv(OUTPUT_CSV)
    scraped_slugs = get_existing_slugs(OUTPUT_CSV)
    logger.info(f"Loaded {len(scraped_slugs)} already scraped connections from {OUTPUT_CSV}.")

    logger.info("Connecting to Chrome via DevTools Protocol...")
    tab_id, ws_url = open_devtools_tab(CONNECTIONS_URL)
    logger.info(f"Spawned dedicated scraper tab (ID: {tab_id}).")

    req_id = 1
    stalled_count = 0
    max_stalled = 15  # Reached the absolute end of the connection list

    try:
        async with websockets.connect(ws_url, max_size=20_000_000) as ws:
            await ws.send(json.dumps({"id": req_id, "method": "Page.enable"}))
            req_id += 1
            await asyncio.sleep(6.0)

            # Detect total reported connections
            reported_total = await cdp_eval(ws, TOTAL_CONNECTIONS_COUNT_JS, req_id)
            req_id += 1
            if reported_total:
                logger.info(f"LinkedIn reports: {reported_total:,} total connections on account.")
                target_total = reported_total

            logger.info("Starting human-paced scroll and connection recording loop...")
            scroll_round = 0

            while len(scraped_slugs) < target_total and stalled_count < max_stalled:
                scroll_round += 1

                # 1. Extract currently visible / loaded connections
                current_batch = await cdp_eval(ws, EXTRACT_CONNECTIONS_JS, req_id)
                req_id += 1

                newly_found = []
                if current_batch:
                    for person in current_batch:
                        slug = person.get("slug")
                        if slug and slug not in scraped_slugs:
                            scraped_slugs.add(slug)
                            newly_found.append(person)

                if newly_found:
                    append_connections_to_csv(OUTPUT_CSV, newly_found)
                    stalled_count = 0
                    logger.info(
                        f"[Progress] Recorded {len(newly_found)} new connections "
                        f"(Total: {len(scraped_slugs)}/{target_total} | {len(scraped_slugs)*100/target_total:.1f}%)"
                    )
                else:
                    stalled_count += 1
                    logger.debug(f"No new connections loaded in round {scroll_round} (Stall {stalled_count}/{max_stalled})")

                # 2. Perform human-fashion scroll on workspace container
                await cdp_eval(ws, SCROLL_WORKSPACE_JS, req_id)
                req_id += 1

                # 3. Organic human pause
                # 80% natural pause (1.2s - 2.2s), 15% reading pause (3.0s - 4.5s), 5% slight pause (5.0s - 7.0s)
                r = random.random()
                if r < 0.80:
                    delay = random.uniform(1.2, 2.2)
                elif r < 0.95:
                    delay = random.uniform(2.8, 4.2)
                else:
                    delay = random.uniform(5.0, 7.0)

                await asyncio.sleep(delay)

                # Periodic status checkpoint
                if scroll_round % 25 == 0:
                    logger.info(
                        f"--- Checkpoint: {len(scraped_slugs)}/{target_total} connections saved to CSV | "
                        f"Scroll Round {scroll_round} ---"
                    )

            logger.info("=" * 60)
            logger.info(f"SCRAPING COMPLETE! Successfully recorded {len(scraped_slugs)} connections.")
            logger.info(f"Saved to: {OUTPUT_CSV}")
            logger.info("=" * 60)

    except Exception as e:
        logger.exception(f"Exception during connection scraping: {e}")
    finally:
        logger.info("Cleaning up scraper tab...")
        close_devtools_tab(tab_id)


if __name__ == "__main__":
    asyncio.run(run_scraper())
