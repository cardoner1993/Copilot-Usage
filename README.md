# GitHub Copilot Usage Dashboard

A Flask web app that fetches GitHub Copilot usage data from the GitHub API and displays it in an interactive dashboard.

## What it does

- Connects to the GitHub API using your personal access token
- Fetches Copilot data for your organisation and/or enterprise:
  - **Usage** — daily suggestion and acceptance counts (legacy API)
  - **Metrics** — richer daily stats including per-model and per-language breakdowns (preferred)
  - **Seats** — which users have a Copilot seat assigned and when they were last active
- Displays everything in a browser dashboard with:
  - Summary stats (total suggestions, acceptances, acceptance rate, active users)
  - Charts for daily suggestions, acceptance rate over time, and active users
  - Language breakdown (doughnut chart)
  - Model usage breakdown (bar chart + table)
  - Seat assignment table
  - Raw API response viewer
- Caches API responses for 5 minutes to avoid hitting rate limits

## Requirements

- Python 3.9+
- A GitHub personal access token with the `copilot` read permissions for your org/enterprise

## Setup

1. Clone the repo and create a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install flask requests python-dotenv
```

2. Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

Edit `.env`:

```
GITHUB_TOKEN=ghp_yourTokenHere
GITHUB_ORG=your-org-name
GITHUB_ENTERPRISE=your-enterprise-slug   # optional, leave blank if not applicable
```

- `GITHUB_TOKEN` **(required)** — your GitHub personal access token
- `GITHUB_ORG` *(optional)* — your GitHub organisation slug (e.g. `my-company`)
- `GITHUB_ENTERPRISE` *(optional)* — your GitHub Enterprise slug (e.g. `my-enterprise`)

At least one of `GITHUB_ORG` or `GITHUB_ENTERPRISE` must be set, otherwise no data will be fetched.

3. Run the app:

```bash
python app.py
```

4. Open your browser at [http://localhost:5000](http://localhost:5000)

## Dashboard tabs

| Tab | What it shows |
|---|---|
| **Overview** | Daily suggestions/acceptances chart, acceptance rate over time, active users, language breakdown |
| **Models** | Which AI models were used, how many suggestions each generated |
| **Seats** | All users with a Copilot seat, assignment date, last active date and editor |
| **Raw Data** | The full JSON response from the API, useful for debugging |

## API Endpoints

The app exposes these endpoints (used by the dashboard UI):

| Endpoint | Description |
|---|---|
| `GET /api/usage` | Legacy Copilot usage stats |
| `GET /api/metrics` | Copilot metrics (preferred, includes model/language detail) |
| `GET /api/seats` | Copilot seat assignments |
| `GET /api/all` | All of the above combined (used by the UI) |

## Notes

- The dashboard prefers the `/metrics` API over `/usage` when data is available, as it contains more detail.
- If both `GITHUB_ORG` and `GITHUB_ENTERPRISE` are set, both are queried and their data is available in the raw response.
- API results are cached in memory for 5 minutes. Click **Refresh** in the UI to force a reload (still subject to the cache window).
