"""Sentinel Dashboard - Web-based control center.

This module implements the Sentinel dashboard, a Dash web application
that provides a graphical control center for the Sentinel bounty
hunting system. It allows users to start and stop the daemon process,
view active bounty targets, attempt or dismiss targets, and configure
filtering criteria such as minimum bounty amount and accepted currencies.

The dashboard communicates with the daemon through a shared ``state.json``
file, enabling decoupled operation between the UI and the background
scanning process.
"""

import json
import os
import subprocess

import dash
import dash_mantine_components as dmc
import requests
from dash import ALL, Input, Output, State, callback_context, dcc, html
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()
GITHUB_PAT = os.getenv("GITHUB_PAT")

# Initialize Dash app
app = dash.Dash(
    __name__,
    external_stylesheets=[
        "https://fonts.googleapis.com/css2?"
        "family=Inter:wght@100;200;300;400;500;900&display=swap"
    ],
)

# Use an absolute path for the state file
STATE_FILE = os.path.join(os.path.dirname(__file__), "state.json")
DAEMON_SCRIPT = os.path.join(os.path.dirname(__file__), "daemon.py")


def read_state():
    """Read the current application state from the state file.

    Returns a dictionary containing the last scan timestamp, active
    targets, system status, filter configuration, and daemon process
    ID. If the state file is missing or corrupted, a default state
    dictionary is returned instead.

    Returns:
        dict: The current state with keys ``last_scan``,
            ``active_targets``, ``system_status``, ``filters``,
            and ``daemon_process``.
    """
    try:
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "last_scan": "Never",
            "active_targets": [],
            "system_status": "Error",
            "filters": {"min_bounty": 0, "currencies": []},
            "daemon_process": None,
        }


def write_state(state):
    """Write the application state to the state file.

    Args:
        state (dict): The complete state dictionary to persist.

    Returns:
        None
    """
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=4)


app.layout = dmc.MantineProvider(
    forceColorScheme="dark",
    children=[
        dmc.Container(
            [
                html.Div(
                    [
                        dmc.Title(
                            "Sentinel Control Center",
                            order=1,
                            style={
                                "fontSize": "2.5rem",
                                "fontWeight": 900,
                                "margin": "1rem 0",
                            },
                        )
                    ],
                    style={"textAlign": "center"},
                ),
                dmc.Paper(
                    [
                        dmc.Title("C2 Control Panel", order=3, mb="md"),
                        dmc.Group(
                            [
                                dmc.Button(
                                    "Start Daemon",
                                    id="start-daemon-btn",
                                    color="green",
                                ),
                                dmc.Button(
                                    "Stop Daemon",
                                    id="stop-daemon-btn",
                                    color="red",
                                ),
                                dmc.Badge(
                                    "Daemon Status: Unknown",
                                    id="daemon-status-badge",
                                    variant="light",
                                    size="lg",
                                ),
                            ],
                            grow=True,
                            mb="md",
                        ),
                        dmc.Group(
                            [
                                dmc.NumberInput(
                                    label="Minimum Bounty ($)",
                                    id="min-bounty-input",
                                    min=0,
                                    step=50,
                                    style={"width": "200px"},
                                ),
                                dmc.MultiSelect(
                                    label="Currencies",
                                    id="currencies-multiselect",
                                    data=["USD", "USDC", "ETH", "BTC", "SOL"],
                                    style={"width": "400px"},
                                ),
                            ],
                            grow=True,
                        ),
                    ],
                    shadow="sm",
                    p="lg",
                    withBorder=True,
                    mb="xl",
                ),
                dmc.Group(
                    [
                        dmc.Text("Last Scan:"),
                        dmc.Text(id="last-scan-time", fw=700),
                    ],
                    justify="center",
                    gap="xs",
                    style={"marginBottom": "1rem"},
                ),
                dmc.Center([html.Div(id="targets-container")]),
                dcc.Interval(
                    id="interval-component", interval=5 * 1000, n_intervals=0
                ),
                dcc.Store(id="action-store"),
            ],
            fluid=True,
            style={"fontFamily": "'Inter', sans-serif"},
        )
    ],
)


@app.callback(
    [
        Output("last-scan-time", "children"),
        Output("targets-container", "children"),
        Output("daemon-status-badge", "children"),
        Output("daemon-status-badge", "color"),
        Output("min-bounty-input", "value"),
        Output("currencies-multiselect", "value"),
    ],
    [Input("interval-component", "n_intervals"), Input("action-store", "data")],
)
def update_dashboard(n, action_data):
    """Refresh the dashboard display from the current state.

    Reads the shared state file and renders the last scan time, active
    targets table, daemon status badge, and current filter values.
    Also checks whether the daemon process is still alive and updates
    the state if the process has terminated.

    Args:
        n (int): The number of interval ticks (unused but required
            by the Dash callback signature).
        action_data (dict or None): Data from the action store used
            to trigger refreshes after user actions.

    Returns:
        tuple: A 6-element tuple containing:
            - last_scan (str): The last scan timestamp.
            - table_content (dash.html.Component): The targets table
              or a "no targets" message.
            - daemon_status (str): Human-readable daemon status.
            - daemon_color (str): Badge color for the status.
            - min_bounty (int): The configured minimum bounty.
            - currencies (list): The list of accepted currencies.
    """
    state = read_state()
    last_scan = state.get("last_scan", "Never")
    active_targets = state.get("active_targets", [])
    daemon_pid = state.get("daemon_process")

    if daemon_pid:
        try:
            os.kill(daemon_pid, 0)
            daemon_status = f"Running (PID: {daemon_pid})"
            daemon_color = "green"
        except OSError:
            daemon_status = "Stopped"
            daemon_color = "red"
            if state["daemon_process"] is not None:
                state["daemon_process"] = None
                write_state(state)
    else:
        daemon_status = "Stopped"
        daemon_color = "red"

    if not active_targets:
        table_content = dmc.Text("No active targets acquired.", ta="center")
    else:
        header = html.Thead(
            html.Tr(
                [
                    html.Th("URL"),
                    html.Th("Amount"),
                    html.Th("Status"),
                    html.Th("Actions"),
                ]
            )
        )
        rows = []
        for i, target in enumerate(active_targets):
            rows.append(
                html.Tr(
                    [
                        html.Td(
                            dmc.Anchor(
                                target["url"],
                                href=target["url"],
                                target="_blank",
                            )
                        ),
                        html.Td(f"${target['amount']}"),
                        html.Td(dmc.Badge(target["status"])),
                        html.Td(
                            dmc.Group(
                                [
                                    dmc.Button(
                                        "Attempt",
                                        id={"type": "attempt-btn", "index": i},
                                        color="green",
                                        size="xs",
                                    ),
                                    dmc.Button(
                                        "Dismiss",
                                        id={"type": "dismiss-btn", "index": i},
                                        color="red",
                                        size="xs",
                                    ),
                                ]
                            )
                        ),
                    ]
                )
            )
        body = html.Tbody(rows)
        table_content = dmc.Table(
            children=[header, body],
            striped=True,
            highlightOnHover=True,
            withTableBorder=True,
        )

    filters = state.get("filters", {})
    min_bounty = filters.get("min_bounty", 0)
    currencies = filters.get("currencies", [])

    return last_scan, table_content, daemon_status, daemon_color, min_bounty, currencies


@app.callback(
    Output("action-store", "data", allow_duplicate=True),
    [
        Input({"type": "attempt-btn", "index": ALL}, "n_clicks"),
        Input({"type": "dismiss-btn", "index": ALL}, "n_clicks"),
    ],
    prevent_initial_call=True,
)
def handle_target_actions(attempt_clicks, dismiss_clicks):
    """Handle Attempt and Dismiss button clicks for bounty targets.

    Determines which button was clicked and performs the corresponding
    action:

    - **Dismiss**: Removes the target from the active list and adds
      its URL to the dismissed (graveyard) list so it won't reappear.
    - **Attempt**: Posts a ``/attempt`` comment to the GitHub issue
      via the GitHub API and updates the target's status accordingly.

    Args:
        attempt_clicks (list): Click counts for all attempt buttons.
        dismiss_clicks (list): Click counts for all dismiss buttons.

    Returns:
        dict or dash.no_update: An action descriptor dictionary
            (e.g. ``{"action": "dismiss", "index": 2}``) if an action
            was performed, otherwise ``dash.no_update``.
    """
    ctx = callback_context
    if not ctx.triggered or ctx.triggered[0]["value"] is None:
        return dash.no_update

    try:
        button_id = ctx.triggered[0]["prop_id"].split(".")[0]
        button_id_dict = json.loads(button_id)
        action_type = button_id_dict["type"]
        target_index = int(button_id_dict["index"])

        state = read_state()
        active_targets = state.get("active_targets", [])

        if target_index >= len(active_targets):
            return dash.no_update

        if action_type == "dismiss-btn":
            target = active_targets.pop(target_index)
            if "dismissed_targets" not in state:
                state["dismissed_targets"] = []
            if target["url"] not in state["dismissed_targets"]:
                state["dismissed_targets"].append(target["url"])

            state["active_targets"] = active_targets
            write_state(state)
            return {"action": "dismiss", "index": target_index}

        elif action_type == "attempt-btn":
            target = active_targets[target_index]
            comments_url = target.get("comments_url")
            if comments_url and GITHUB_PAT:
                headers = {
                    "Authorization": f"Bearer {GITHUB_PAT}",
                    "Accept": "application/vnd.github.v3+json",
                }
                payload = {
                    "body": "/attempt\n\nReady to execute. "
                    "Local environment spun up."
                }
                response = requests.post(
                    comments_url, headers=headers, json=payload
                )
                if response.status_code == 201:
                    active_targets[target_index]["status"] = "Strike Initiated"
                else:
                    active_targets[target_index]["status"] = (
                        f"Strike Failed ({response.status_code})"
                    )

                state["active_targets"] = active_targets
                write_state(state)
                return {"action": "attempt", "index": target_index}
    except Exception as e:
        print(f"Error handling action: {e}")

    return dash.no_update


@app.callback(
    Output("action-store", "data", allow_duplicate=True),
    [
        Input("start-daemon-btn", "n_clicks"),
        Input("stop-daemon-btn", "n_clicks"),
    ],
    prevent_initial_call=True,
)
def control_daemon(start_clicks, stop_clicks):
    """Start or stop the daemon subprocess based on button clicks.

    - **Start**: Spawns ``daemon.py`` as a detached background process
      and records its PID in the state file.
    - **Stop**: Sends a kill signal (SIGKILL) to the daemon process
      and clears the PID from the state file.

    Args:
        start_clicks (int): Click count for the start button.
        stop_clicks (int): Click count for the stop button.

    Returns:
        dict or dash.no_update: An action descriptor dictionary
            (e.g. ``{"action": "start"}``) if an action was performed,
            otherwise ``dash.no_update``.
    """
    ctx = callback_context
    button_id = ctx.triggered[0]["prop_id"].split(".")[0]
    state = read_state()

    if button_id == "start-daemon-btn":
        if state.get("daemon_process") is None:
            process = subprocess.Popen(
                ["python", DAEMON_SCRIPT],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=(
                    subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                ),
            )
            state["daemon_process"] = process.pid
            write_state(state)
            return {"action": "start"}

    elif button_id == "stop-daemon-btn":
        pid = state.get("daemon_process")
        if pid:
            try:
                os.kill(pid, 9)
            except OSError:
                pass
            state["daemon_process"] = None
            write_state(state)
            return {"action": "stop"}

    return dash.no_update


@app.callback(
    Output("action-store", "data", allow_duplicate=True),
    [
        Input("min-bounty-input", "value"),
        Input("currencies-multiselect", "value"),
    ],
    prevent_initial_call=True,
)
def update_filters(min_bounty, currencies):
    """Persist updated filter settings to the state file.

    Updates the minimum bounty threshold and accepted currency list
    in the shared state so the daemon picks up the new filters on
    its next scan cycle.

    Args:
        min_bounty (int or None): The minimum bounty amount in USD.
        currencies (list or None): The list of accepted currency codes.

    Returns:
        dict or dash.no_update: An action descriptor dictionary
            ``{"action": "filter_update"}`` if filters were updated,
            otherwise ``dash.no_update``.
    """
    if min_bounty is None and currencies is None:
        return dash.no_update

    state = read_state()
    if "filters" not in state:
        state["filters"] = {}

    state["filters"]["min_bounty"] = min_bounty
    state["filters"]["currencies"] = currencies
    write_state(state)
    return {"action": "filter_update"}


if __name__ == "__main__":
    initial_state = read_state()
    if initial_state.get("daemon_process") is not None:
        initial_state["daemon_process"] = None
        write_state(initial_state)
    app.run(debug=True)
