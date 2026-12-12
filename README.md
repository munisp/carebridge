# CareBridge Africa

**Version 0.7.0 • supervised automation pilot**

Read the [production readiness assessment](docs/PRODUCTION.md) first. It supersedes earlier infrastructure and integration guidance. The current build is for synthetic staging only.

Read the [supervisor guide](docs/OVERSIGHT.md) for the review queue, decision log, new permissions, responder handoffs and financial holds. It supersedes earlier instructions for those workflows.

Start with [the new workflow and deployment guide](docs/AUTOMATION.md). Run `python pilot.py --serve` in a clean environment after installing requirements.txt. This exercises enrollment through simulated settlement and a critical visit drill. The 0.5.0 guide supersedes earlier screening, visit, pagination and payment instructions.

Start with [Care desk and mobile pilot](docs/CARE-DESK.md). Run python main.py and open http://127.0.0.1:8113/desk.html after installing requirements. This guide supersedes earlier pricing and workflow notes.

## Live connections

Start with [the live demo and deployment guide](docs/LIVE.md). After installing requirements.txt, run python live_demo.py for a disposable beneficiary, sponsor and caregiver session. Use fictional data only. Messages are simulated. [See the test dashboard](docs/Live-Preview.png).

## Family and network pilot

Read FAMILY.md and preview the synthetic dashboard in Family-Preview.png. Select Billing for a family with recorded consent. Use the tier table in CARE-DESK.md. The membership pays for coordination. Care bills are separate. Full processor cancellation disables coordination. Beneficiary withdrawal stops local access and queues cancellation at period end for subscriptions with a known ID. Review outstanding checkout sessions manually and reconcile provider commitments and exceptions. A pause or reactivation requires operator review.

Configure FHIR_URL, FHIR_TENANT and FHIR_TOKEN to look up free slots for a staff-entered provider schedule. Verify that it belongs to the assigned provider and reconfirm the slot before recording a visit. The slot lookup does not book a FHIR appointment. Conditional export is separate. No real background-check vendor or provider is connected. Before live use validate consent language, caregiver evidence, private data processing, medical escalation and cross-border operating scope with qualified advisers.

Start with [the release and verification guide](docs/OPERATIONS.md). The desktop walkthrough uses synthetic records, a local database and simulated permissions. The deployed configuration requires a separate identity realm, service credentials, payment environment and Kubernetes target. The source and Git bundle contain no configured remote.



Internal family coordination console. Start with docs/CareBridge-Launch-Plan.pdf and docs/CareBridge-Model.xlsx. All prices, budgets, service levels and partner counts are hypotheses.

## Walkthrough

1. Add a provider and record a synthetic verification reference after review. Record an individual caregiver review with four distinct synthetic evidence references. Enroll a family using aliases only. A sponsor never gets automatic access to the beneficiary’s information.
2. Record consent and simulate a 30-day membership receipt. Choose a request to assign a verified same-city provider by open workload. Tier allowances are 1, 2, 4 or 8 requests per period.
3. Record provider confirmation and a visit date inside the paid period. Confirm completion on or after the date. Internal prompts identify overdue bookings, attendance checks and approaching renewal. The scheduler holds expired memberships. Cancellation stops new requests. Resolve any real provider commitments separately.
4. Simulate reversal of the most recent payment. The activity index records operations. Nothing is billed or transmitted.

## Family updates

Read [the family and vetting guide](docs/FAMILY.md). The original planning documents predate this release. The dashboard is an administrative tool. It cannot diagnose or verify physical presence.

## Quick start

Use a clean Python 3.12 environment and synthetic data. From this folder on macOS or Linux run the following commands.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

Open http://127.0.0.1:8113 in a browser. The first visit seeds examples. Data persists in local.db. Refresh to see scheduled updates or changes from another operator. The default demo has no live payment, messaging or submission actions. The Export button downloads the current view including activity, which may contain sensitive entries. Keep it private.

For all three languages install Go 1.24+, Rust 1.85+ and Make. In the activated environment run make build test then sh start.sh after stopping the Python demo. Go handles ingress, Python owns business logic and persistence, and Rust runs a calculation with a Python fallback in quick start. Browser screens use plain HTML, CSS and JavaScript. See docs/OPERATIONS.md for production gaps, lakehouse examples, infrastructure options and configuration.

## HTTP contract

GET /api returns rows, actions, metrics, recent history and the current revision. POST /api requires JSON with action, fields (string values including the selected record id) and rev. Set a fresh Idempotency-Key per operation and reuse it only for retries. The last 500 keys are remembered per workspace. On conflict, reload and reconcile. The forms in web/config.js enumerate accepted field names. The database retains the event index separately from the last 100 displayed events. Logged actions are not a complete audit of field changes.


## Browser verification

After make build, stop the running demo, install Playwright with python -m pip install playwright and run python -m playwright install chromium. Run python browser_check.py from the project root in a clean demo environment with no database or identity variables set. This uses a temporary SQLite database. CHROME_BIN optionally selects an installed Chromium executable.
