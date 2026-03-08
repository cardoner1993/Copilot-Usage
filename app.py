import os
import time
import logging
from flask import Flask, render_template, jsonify
import requests
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_ORG = os.getenv("GITHUB_ORG")
GITHUB_ENTERPRISE = os.getenv("GITHUB_ENTERPRISE")

if not GITHUB_TOKEN:
    logger.warning("GITHUB_TOKEN is not set — API requests will fail")

HEADERS = {
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

# Simple in-memory cache: key -> (timestamp, data)
_cache = {}
CACHE_TTL = 300  # seconds


def _safe_error_message(response):
    """Extract an error message from a response, handling non-JSON bodies."""
    try:
        return response.json().get("message", "Unknown error")
    except (ValueError, AttributeError):
        return response.text[:200] or "Unknown error"


def _cached_fetch(cache_key, fetch_fn):
    """Return cached data if fresh, otherwise call fetch_fn and cache the result."""
    now = time.time()
    if cache_key in _cache:
        ts, data = _cache[cache_key]
        if now - ts < CACHE_TTL:
            logger.info("Cache hit for %s", cache_key)
            return data
    data = fetch_fn()
    _cache[cache_key] = (now, data)
    return data


def _fetch_github_json(url, label):
    """Fetch JSON from a GitHub API endpoint with standard error handling.

    Returns:
        tuple: (records_or_none, error_dict_or_none)
    """
    logger.info("Fetching %s from %s", label, url)
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            records = response.json()
            count = len(records) if isinstance(records, list) else 1
            logger.info("Received %d record(s) for %s", count, label)
            return records, None
        error_msg = _safe_error_message(response)
        logger.warning("%s request failed [%d]: %s", label, response.status_code, error_msg)
        return None, {"status": response.status_code, "message": error_msg}
    except requests.exceptions.RequestException as exc:
        logger.error("Network error fetching %s: %s", label, exc)
        return None, {"status": 0, "message": str(exc)}


def _fetch_for_scopes(path_template, data_key):
    """Fetch from org and/or enterprise endpoints for a given API path.

    Args:
        path_template: URL path with a ``{scope_value}`` placeholder,
            e.g. ``"orgs/{scope_value}/copilot/usage"``.
        data_key: base key name used in the returned dict (e.g. ``"usage"``).

    Returns:
        dict with ``org_{data_key}``, ``enterprise_{data_key}``, and
        corresponding ``_error`` keys as appropriate.
    """
    results = {}
    scopes = []
    if GITHUB_ORG:
        scopes.append(("org", f"orgs/{GITHUB_ORG}"))
    if GITHUB_ENTERPRISE:
        scopes.append(("enterprise", f"enterprises/{GITHUB_ENTERPRISE}"))

    for prefix, scope_path in scopes:
        url = f"https://api.github.com/{scope_path}/{path_template}"
        label = f"{prefix} {data_key}"
        records, error = _fetch_github_json(url, label)
        if records is not None:
            results[f"{prefix}_{data_key}"] = records
        if error is not None:
            results[f"{prefix}_{data_key}_error"] = error

    return results


def fetch_copilot_usage():
    """Fetch Copilot usage data from the GitHub API.

    Attempts to retrieve usage statistics from both the organisation and
    enterprise endpoints (depending on which environment variables are set).

    The legacy /copilot/usage endpoint returns a list of daily usage records,
    each containing:
        - date: ISO date string
        - total_suggestions_count: total number of suggestions shown
        - total_acceptances_count: total number of suggestions accepted
        - total_lines_suggested: total lines of code suggested
        - total_lines_accepted: total lines of code accepted
        - total_active_users: number of unique active users
        - breakdown: list of per-language/per-editor breakdowns

    Returns:
        dict: A dictionary with keys:
            - "org_usage" (list): Daily usage records for the organisation,
              present only if GITHUB_ORG is set and the request succeeds.
            - "org_usage_error" (dict): Error details if the org request fails,
              containing "status" (int) and "message" (str).
            - "enterprise_usage" (list): Daily usage records for the enterprise,
              present only if GITHUB_ENTERPRISE is set and the request succeeds.
            - "enterprise_usage_error" (dict): Error details if the enterprise
              request fails, containing "status" (int) and "message" (str).

    Raises:
        requests.exceptions.RequestException: If a network-level error occurs
            (e.g. DNS failure, connection timeout).
    """
    return _fetch_for_scopes("copilot/usage", "usage")


def fetch_copilot_seats():
    """Fetch Copilot seat assignments for the organisation.

    Retrieves the list of users who have been assigned a GitHub Copilot seat,
    along with metadata such as when the seat was assigned and when the user
    was last active.

    Returns:
        dict | None: A dictionary containing:
            - "total_seats" (int): Total number of seats purchased.
            - "seats" (list): List of seat objects, each with:
                - "assignee": GitHub user object (login, avatar_url, etc.)
                - "created_at": ISO timestamp of seat assignment.
                - "last_activity_at": ISO timestamp of last Copilot activity.
                - "last_activity_editor": Editor used in the last session.
                - "plan_type": Copilot plan type (e.g. "business").
            Returns None if GITHUB_ORG is not configured.
            Returns a dict with "error" and "status" keys if the request fails.

    Raises:
        requests.exceptions.RequestException: If a network-level error occurs.
    """
    if not GITHUB_ORG:
        logger.warning("GITHUB_ORG not set; skipping seats fetch")
        return None

    all_seats = []
    total_seats = 0
    page = 1
    per_page = 100

    while True:
        url = (
            f"https://api.github.com/orgs/{GITHUB_ORG}/copilot/billing/seats"
            f"?per_page={per_page}&page={page}"
        )
        logger.info("Fetching Copilot seats page %d from %s", page, url)
        try:
            response = requests.get(url, headers=HEADERS, timeout=10)
            if response.status_code != 200:
                error_msg = _safe_error_message(response)
                logger.warning("Seats request failed [%d]: %s", response.status_code, error_msg)
                return {"error": error_msg, "status": response.status_code}
            data = response.json()
            total_seats = data.get("total_seats", total_seats)
            seats = data.get("seats", [])
            all_seats.extend(seats)
            if len(seats) < per_page:
                break
            page += 1
        except requests.exceptions.RequestException as exc:
            logger.error("Network error fetching seats: %s", exc)
            return {"error": str(exc), "status": 0}

    logger.info("Received %d seat(s) total", len(all_seats))
    return {"total_seats": total_seats, "seats": all_seats}


def fetch_copilot_metrics():
    """Fetch Copilot metrics from the newer GitHub Copilot Metrics API.

    This endpoint provides richer data than the legacy /usage endpoint,
    including per-model and per-editor breakdowns. Each daily record contains:
        - date: ISO date string
        - total_active_users: unique users active on that day
        - copilot_ide_code_completions: nested object with:
            - editors[]: list of editors used, each with:
                - models[]: list of models used, each with:
                    - name: model identifier (e.g. "gpt-4o")
                    - languages[]: per-language stats with:
                        - name: language name
                        - total_code_suggestions: suggestions shown
                        - total_code_acceptances: suggestions accepted
                        - total_code_lines_suggested: lines suggested
                        - total_code_lines_accepted: lines accepted

    Returns:
        dict: A dictionary with keys:
            - "org_metrics" (list): Daily metrics for the organisation,
              present only if GITHUB_ORG is set and the request succeeds.
            - "org_metrics_error" (dict): Error details if the org request
              fails, containing "status" (int) and "message" (str).
            - "enterprise_metrics" (list): Daily metrics for the enterprise,
              present only if GITHUB_ENTERPRISE is set and the request succeeds.
            - "enterprise_metrics_error" (dict): Error details if the enterprise
              request fails, containing "status" (int) and "message" (str).

    Raises:
        requests.exceptions.RequestException: If a network-level error occurs.
    """
    return _fetch_for_scopes("copilot/metrics", "metrics")


@app.route("/")
def index():
    return render_template("index.html",
                           org=GITHUB_ORG,
                           enterprise=GITHUB_ENTERPRISE)


@app.route("/api/usage")
def api_usage():
    return jsonify(_cached_fetch("usage", fetch_copilot_usage))


@app.route("/api/seats")
def api_seats():
    return jsonify(_cached_fetch("seats", fetch_copilot_seats))


@app.route("/api/metrics")
def api_metrics():
    return jsonify(_cached_fetch("metrics", fetch_copilot_metrics))


@app.route("/api/all")
def api_all():
    return jsonify({
        "usage": _cached_fetch("usage", fetch_copilot_usage),
        "seats": _cached_fetch("seats", fetch_copilot_seats),
        "metrics": _cached_fetch("metrics", fetch_copilot_metrics),
    })


if __name__ == "__main__":
    app.run(debug=True, port=5000)
