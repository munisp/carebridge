# CareBridge Africa

Internal family coordination console. Start with docs/CareBridge-Launch-Plan.pdf and docs/CareBridge-Model.xlsx. All prices, budgets, service levels and partner counts are hypotheses.

## Walkthrough

1. Add a provider and record a synthetic verification reference after review. Enroll a family using aliases only. A sponsor never gets automatic access to the beneficiary’s information.
2. Record consent and simulate a 30-day membership receipt. Choose a request to assign a verified same-city provider by open workload. Tier allowances are 1, 2, 4 or 8 requests per period.
3. Record provider confirmation and a visit date inside the paid period. Confirm completion on or after the date. Internal prompts identify overdue bookings, attendance checks and approaching renewal. The scheduler holds expired memberships. Cancellation stops new requests. Resolve any real provider commitments separately.
4. Simulate reversal of the most recent payment. The activity index records operations. Nothing is billed or transmitted.

## Operating limits

Only the internal console exists. A live launch needs separate sponsor, beneficiary and provider access, identity verification, consent scope and expiry, signed provider contracts, documented complaints and cancellation handling, hosted checkout, payment reconciliation and reviewed notifications. Payment references simulate a workflow. The app never diagnoses, treats or binds insurance. The US sponsor pays for administrative coordination and medical bills stay separate. Follow the expansion gates and regulatory review in the plan before operating.
## Quick start

Use a clean Python 3.12 environment and synthetic data. From this folder on macOS or Linux run the following commands.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

Open http://127.0.0.1:8113 in a browser. The first visit seeds examples. Data persists in local.db. Refresh to see scheduled updates or changes from another operator. The server has no live payment, messaging or submission actions. The Export button downloads the current view including activity, which may contain sensitive entries. Keep it private.

For all three languages install Go 1.24+, Rust 1.85+ and Make. In the activated environment run make build test then sh start.sh after stopping the Python demo. Go handles ingress, Python owns business logic and persistence, and Rust runs a calculation with a Python fallback in quick start. Browser screens use plain HTML, CSS and JavaScript. See docs/OPERATIONS.md for production gaps, lakehouse examples, infrastructure options and configuration.

## HTTP contract

GET /api returns rows, actions, metrics, recent history and the current revision. POST /api requires JSON with action, fields (string values including the selected record id) and rev. Set a fresh Idempotency-Key per operation and reuse it only for retries. The last 500 keys are remembered per workspace. On conflict, reload and reconcile. The forms in web/config.js enumerate accepted field names. The database retains the event index separately from the last 100 displayed events. Logged actions are not a complete audit of field changes.


## Browser verification

After make build, stop the running demo, install Playwright with python -m pip install playwright and run python -m playwright install chromium. Run python browser_check.py from the project root in a clean demo environment with no database or identity variables set. This uses a temporary SQLite database. CHROME_BIN optionally selects an installed Chromium executable.
