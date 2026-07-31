# Sentinel

> Automated GitHub bounty hunting system with a web-based command and control center.

Sentinel continuously scans GitHub issues for open, unassigned bounty tasks — specifically those labeled under the [Algora](https://algora.io) bounty program — and surfaces high-value targets that match your filtering criteria. A built-in dashboard lets you review, attempt, and dismiss targets without leaving the browser.

---

## Table of Contents

- [Architecture](#architecture)
- [Features](#features)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Setup](#setup)
- [Configuration](#configuration)
- [Execution](#execution)
- [State File Reference](#state-file-reference)
- [How It Works](#how-it-works)
- [Development](#development)

---

## Architecture

Sentinel follows a decoupled two-process architecture connected through a shared JSON state file:

```
┌──────────────────────────────────────────────────────────┐
│                     Sentinel System                      │
│                                                          │
│  ┌──────────────┐    read/write    ┌─────────────────┐   │
│  │   Daemon     │◄────────────────►│   state.json    │   │
│  │ (daemon.py)  │                  │  (shared state) │   │
│  │ Background   │                  └────────┬────────┘   │
│  │ scanner      │                           │            │
│  └──────────────┘                           │            │
│         ▲                                   │            │
│         │ subprocess.Popen                  │            │
│         │                                   ▼            │
│  ┌──────┴──────────────────────────────────────────────┐ │
│  │              Dashboard (dashboard.py)               │ │
│  │         Dash + Mantine Components Web UI            │ │
│  │  • Start/Stop daemon   • View targets table         │ │
│  │  • Attempt targets     • Dismiss targets            │ │
│  │  • Configure filters   • Monitor scan status        │ │
│  └─────────────────────────────────────────────────────┘ │
│                                                          │
└──────────────────────────────────────────────────────────┘
                         │
                         ▼
              ┌─────────────────────┐
              │  GitHub API (REST)  │
              │  Search Issues +    │
              │  Comments endpoints │
              └─────────────────────┘
```

### Components

| Component | File | Role |
|-----------|------|------|
| **Daemon** | `Sentinel/daemon.py` | Background thread that polls the GitHub Search Issues API every 10 minutes, parses bounty amounts from issue titles and bodies, applies user filters, and writes matching targets to `state.json`. |
| **Dashboard** | `Sentinel/dashboard.py` | Dash web application (served on `localhost:8050`) that reads `state.json` on a 5-second interval, renders a live targets table, and provides controls to start/stop the daemon, attempt/dismiss targets, and adjust filters. |
| **State File** | `Sentinel/state.json` | Shared JSON file acting as the communication bridge between the daemon and dashboard. Contains scan timestamps, active targets, dismissed targets, filter settings, and the daemon PID. |

### Communication Flow

1. The **dashboard** spawns the **daemon** as a subprocess via `subprocess.Popen` and records its PID in `state.json`.
2. The **daemon** runs in a background thread, polling GitHub every 10 minutes and writing new targets to `state.json` under a thread lock.
3. The **dashboard** reads `state.json` every 5 seconds (via `dcc.Interval`) and re-renders the UI.
4. User actions (attempt, dismiss, filter changes) are written to `state.json` by the dashboard; the daemon picks up filter changes on its next scan cycle.

---

## Features

- **Automated Bounty Discovery** — Scans GitHub for open, unassigned Algora bounty issues every 10 minutes.
- **Smart Filtering** — Filter by minimum bounty amount and accepted currencies (USD, USDC, ETH, BTC, SOL).
- **One-Click Attempt** — Post a `/attempt` comment directly to a GitHub issue from the dashboard.
- **Target Management** — Dismiss targets to a "graveyard" so they won't reappear in future scans.
- **Live Dashboard** — Dark-themed Mantine UI with real-time status updates and a responsive targets table.
- **Process Control** — Start and stop the daemon subprocess from the web UI with PID tracking.
- **Thread-Safe State** — File-based state with threading locks ensures safe concurrent access.

---

## Project Structure

```
Sentinel-main/
├── .env.example          # Environment variable template
├── .gitignore            # Git ignore rules
├── README.md             # This file
└── Sentinel/
    ├── daemon.py         # Background bounty scanner process
    ├── dashboard.py      # Dash web application (control center)
    ├── requirements.txt   # Python dependencies
    └── state.json        # Shared runtime state (auto-generated)
```

---

## Prerequisites

- **Python 3.9+**
- **pip** (Python package installer)
- A **GitHub Personal Access Token (PAT)** with `repo` and `public_repo` scopes

---

## Setup

### 1. Clone the Repository

```bash
git clone <repository-url>
cd Sentinel-main
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

Activate it:

- **Windows (cmd):**
  ```cmd
  .venv\Scripts\activate
  ```
- **Windows (PowerShell):**
  ```powershell
  .venv\Scripts\Activate.ps1
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  ```

### 3. Install Dependencies

```bash
pip install -r Sentinel/requirements.txt
```

### 4. Configure Environment Variables

Copy the example file and add your GitHub PAT:

```bash
cp .env.example .env
```

Edit `.env` and replace the placeholder with your actual token:

```env
GITHUB_PAT=ghp_your_actual_personal_access_token
```

> **Security Note:** Never commit your `.env` file. It is already listed in `.gitignore`.

---

## Configuration

All runtime configuration is managed through the dashboard UI and persisted in `state.json`. The configurable filters are:

| Filter | Description | Default |
|--------|-------------|---------|
| `min_bounty` | Minimum bounty amount (in USD) for a target to be acquired | `250` |
| `currencies` | List of accepted currency codes to match in issue text | `["USD", "USDC"]` |

Filters can be changed at any time from the dashboard's **C2 Control Panel**. The daemon reads the latest filter values at the start of each scan cycle.

---

## Execution

### Running the Dashboard (Recommended)

The dashboard is the primary entry point. It provides a web UI to start and manage the daemon:

```bash
cd Sentinel
python dashboard.py
```

Then open your browser to:

```
http://localhost:8050
```

From the dashboard you can:

1. Click **Start Daemon** to launch the background scanner.
2. Configure **Minimum Bounty** and **Currencies** filters.
3. Review targets in the table as they appear.
4. Click **Attempt** to post a `/attempt` comment on a GitHub issue.
5. Click **Dismiss** to send a target to the graveyard.
6. Click **Stop Daemon** to terminate the background scanner.

### Running the Daemon Standalone

You can also run the daemon directly (useful for headless servers):

```bash
cd Sentinel
python daemon.py
```

The daemon will initialize `state.json` (if it doesn't exist) and begin scanning immediately. Press `Ctrl+C` to stop.

---

## State File Reference

The `state.json` file is the single source of truth for the system's runtime state:

```json
{
    "last_scan": "2026-04-11 00:29:30",
    "active_targets": [],
    "system_status": "Stopped",
    "filters": {
        "min_bounty": 0,
        "currencies": []
    },
    "daemon_process": null,
    "dismissed_targets": []
}
```

| Key | Type | Description |
|-----|------|-------------|
| `last_scan` | `str` | Timestamp of the most recent scan (`"Never"` if no scan has run). |
| `active_targets` | `list[dict]` | Currently tracked bounty targets with `url`, `amount`, `status`, and `comments_url`. |
| `system_status` | `str` | Daemon lifecycle status (`"Booting"`, `"Running"`, `"Stopped"`). |
| `filters` | `dict` | Active filter configuration with `min_bounty` and `currencies`. |
| `daemon_process` | `int\|null` | PID of the running daemon subprocess, or `null` if stopped. |
| `dismissed_targets` | `list[str]` | URLs of targets the user has dismissed (the "graveyard"). |

---

## How It Works

### Bounty Detection

The daemon queries the GitHub Search Issues API with the following query:

```
q=algora+label:bounty+state:open+no:assignee&sort=created&order=desc
```

For each returned issue, the daemon:

1. Combines the issue title and body into a single text blob.
2. Extracts all dollar amounts using the regex `\$((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?)`.
3. Takes the **maximum** amount found as the bounty value.
4. Checks if the amount meets the `min_bounty` threshold.
5. If currencies are specified, verifies that at least one accepted currency is mentioned in the text.
6. If all filters pass, writes the target to `state.json` (unless it's already active or dismissed).

### Attempt Action

When you click **Attempt** on a target, the dashboard posts a comment to the issue's `comments_url` endpoint via the GitHub REST API:

```json
{
    "body": "/attempt\n\nReady to execute. Local environment spun up."
}
```

A successful response (HTTP `201`) updates the target's status to `"Strike Initiated"`. Any other status code is recorded as `"Strike Failed (HTTP_STATUS)"`.

### Dismiss Action

When you click **Dismiss**, the target is removed from `active_targets` and its URL is added to `dismissed_targets`. The daemon checks this list on future scans and will not re-add dismissed targets.

---

## Development

### Code Style

This project follows [PEP 8](https://peps.python.org/pep-0008/) formatting guidelines:

- Standard library imports are grouped separately from third-party imports.
- All functions and modules include structured docstrings with `Args` and `Returns` sections.
- Line lengths are kept within 79 characters where practical.

### Dependencies

| Package | Purpose |
|---------|---------|
| `requests` | HTTP client for GitHub API calls |
| `python-dotenv` | Environment variable loading from `.env` files |
| `dash` | Web application framework for the dashboard |
| `dash-mantine-components` | Mantine-based UI component library for Dash |

### Running Linting (Optional)

If you use `flake8` or `pycodestyle` for linting:

```bash
pip install flake8
flake8 Sentinel/ --max-line-length=100
```

---

## License

This project is provided as-is for educational and personal use.