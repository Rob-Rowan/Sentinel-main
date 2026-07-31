"""Sentinel Daemon - Background bounty hunting process.

This module implements the Sentinel daemon, a background process that
periodically scans GitHub issues for high-value bounties matching
user-defined filters. Discovered targets are persisted to a shared
state file that the dashboard reads from.

The daemon runs on a 10-minute polling interval and uses the GitHub
Search Issues API to find open, unassigned bounty issues labeled
under the Algora bounty program.
"""

import json
import os
import re
import threading
import time
from datetime import datetime

import requests
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

GITHUB_PAT = os.getenv("GITHUB_PAT")
if not GITHUB_PAT:
    raise ValueError("FATAL: GITHUB_PAT environment variable is missing.")

HEADERS = {
    "Authorization": f"Bearer {GITHUB_PAT}",
    "Accept": "application/vnd.github.v3+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

STATE_FILE = os.path.join(os.path.dirname(__file__), "state.json")
STATE_LOCK = threading.Lock()

BOUNTY_REGEX = r'\$((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?)'


def read_state():
    """Read the current daemon state from the state file.

    Returns a dictionary containing the last scan timestamp, active
    targets, system status, and filter configuration. If the state
    file is missing, empty, or corrupted, a default state dictionary
    is returned instead.

    Returns:
        dict: The current state with keys ``last_scan``,
            ``active_targets``, ``system_status``, and ``filters``.
    """
    with STATE_LOCK:
        try:
            if os.path.exists(STATE_FILE) and os.path.getsize(STATE_FILE) > 0:
                with open(STATE_FILE, "r") as f:
                    return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            pass
    return {
        "last_scan": "Never",
        "active_targets": [],
        "system_status": "Initializing",
        "filters": {"min_bounty": 250, "currencies": ["USD", "USDC"]},
    }


def update_state(last_scan=None, new_target=None, system_status=None):
    """Update the daemon state file with optional fields.

    Reads the current state, applies any provided updates, and writes
    the result back to disk. When ``new_target`` is provided, the target
    is only added if it is not already active and has not been dismissed.

    Args:
        last_scan (str, optional): Timestamp of the most recent scan.
        new_target (dict, optional): A new bounty target dictionary
            containing at minimum a ``url`` key.
        system_status (str, optional): Current daemon status string
            (e.g. ``"Running"``, ``"Stopped"``).

    Returns:
        None
    """
    with STATE_LOCK:
        try:
            if os.path.exists(STATE_FILE) and os.path.getsize(STATE_FILE) > 0:
                with open(STATE_FILE, "r") as f:
                    state = json.load(f)
            else:
                state = {
                    "last_scan": "Never",
                    "active_targets": [],
                    "system_status": "Initializing",
                }

            if last_scan:
                state["last_scan"] = last_scan
            if system_status:
                state["system_status"] = system_status
            if new_target:
                exists_active = any(
                    target["url"] == new_target["url"]
                    for target in state.get("active_targets", [])
                )
                exists_dismissed = (
                    new_target["url"] in state.get("dismissed_targets", [])
                )

                if not exists_active and not exists_dismissed:
                    if "active_targets" not in state:
                        state["active_targets"] = []
                    state["active_targets"].append(new_target)

            with open(STATE_FILE, "w") as f:
                json.dump(state, f, indent=4)
        except Exception as e:
            print(f"[DAEMON] Error updating state.json: {e}")


def sentinel_loop():
    """Continuously scan GitHub for new high-value bounties.

    Runs an infinite loop that queries the GitHub Search Issues API
    every 10 minutes for open, unassigned bounty issues. Each issue
    is parsed for bounty amounts and currency mentions, then filtered
    against the user-configured minimum bounty and accepted currencies.
    Matching targets are persisted to the state file.

    Returns:
        None
    """
    while True:
        try:
            state = read_state()
            filters = state.get("filters", {})
            min_bounty = filters.get("min_bounty", 0)
            currencies = filters.get("currencies", [])
            currency_regex = "|".join(re.escape(c) for c in currencies)

            update_state(system_status="Running")
            url = (
                "https://api.github.com/search/issues?"
                "q=algora+label:bounty+state:open+no:assignee"
                "&sort=created&order=desc"
            )
            response = requests.get(url, headers=HEADERS)

            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            update_state(last_scan=timestamp)

            if response.status_code == 200:
                issues = response.json().get("items", [])
                for issue in issues:
                    title = issue.get("title", "")
                    body = issue.get("body", "") or ""
                    combined_text = title + " " + body

                    amounts = re.findall(BOUNTY_REGEX, combined_text)
                    max_amt = 0
                    if amounts:
                        max_amt = max(
                            [float(amt.replace(",", "")) for amt in amounts]
                        )

                    if max_amt >= min_bounty:
                        if not currencies or re.search(
                            currency_regex, combined_text, re.IGNORECASE
                        ):
                            update_state(
                                new_target={
                                    "url": issue["html_url"],
                                    "amount": max_amt,
                                    "status": "Target Acquired",
                                    "comments_url": issue["comments_url"],
                                }
                            )
            else:
                print(
                    f"[SENTINEL] Error fetching issues: "
                    f"{response.status_code} {response.text}"
                )
        except Exception as e:
            print(f"[SENTINEL] Exception: {e}")

        time.sleep(600)


if __name__ == "__main__":
    initial_state = {
        "last_scan": "Initializing System...",
        "active_targets": [],
        "system_status": "Booting",
        "filters": {"min_bounty": 250, "currencies": ["USD", "USDC"]},
        "daemon_process": None,
    }

    if not os.path.exists(STATE_FILE):
        with open(STATE_FILE, "w") as f:
            json.dump(initial_state, f, indent=4)

    print("Sentinel Daemon initiated. Hunting...")
    update_state(system_status="Running")

    sentinel_thread = threading.Thread(target=sentinel_loop, daemon=True)
    sentinel_thread.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        update_state(system_status="Stopped")
        print("Sentinel Daemon shutting down.")
