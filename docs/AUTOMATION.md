# CareBridge Africa 0.5.0 | Supervised automation pilot

This release implements software workflows across the eight P0 and P1 areas. The built-in demonstration uses synthetic data. CareBridge has no live operator roster, customer enrollment, connected hospital, verified screening company, payment account or emergency service in this package. Do not use it for real care, funds, identity checks or emergency response.

## Run the complete exercise

Extract the ZIP. In the carebridge-africa directory, use a clean Python 3.12 environment.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python pilot.py
python pilot.py --serve
```

The first run exercises the Flask HTTP handlers, persistent queue, application logic and ledger in a temporary SQLite database. It disables outbound requests through the Python requests library. The second run repeats the exercise and leaves the web interface available at [Care desk](http://127.0.0.1:8113/desk.html). Select Journey member and open Settlement. Check the two ledger entries and the visit receipt. Open Network to see the suspended caregiver. The temporary database is discarded on exit. This walkthrough combines roles in one synthetic session.

For a blank practice session with seeded families, run the following command in the same environment.

```sh
DB=practice.db SIMULATE_OPERATIONS=yes python main.py
```

The loopback scheduler processes simulated operations about every 30 seconds. Refresh after each cycle. Simulation treats eligible requests as successful and uses synthetic references. Never promote a demo database into a deployment. The image excludes the simulator and walkthrough. To restore the full repository history, run `git clone carebridge-africa.bundle restored` from the extraction directory.

## What the platform does

| Area | Automatic work | Accountable action or dependency |
|---|---|---|
| P0 verification | Queues candidate checks, matches candidate ID, evaluates all four results and validity, excludes uncleared staff | Obtain consent and verified evidence, connect a screening partner and assign a separate reviewer |
| P0 settlement | Creates test checkout, polls processor, matches amounts and payment intent, posts paired ledger accounts and submits a test Connect transfer | Payer completes checkout. Supervisor accepts evidence. Separate finance reviewer releases transfer |
| P0 emergency response | Persists a local case on supported SOS, reviewed sensor trigger or critical report. Pages the on-call partner and advances through three levels while unacknowledged | An authorized responder must take the case, decide on external coordination, verify contact and document handoff |
| P0 governance | Checks current plan version and review deadline, invalidates approval after a new plan, blocks unresolved cases from authorization | Provider assesses and signs. An independent authorized reviewer approves. Clinical judgment remains with qualified staff |
| P1 scheduling | Matches exact service and city, checks clearance and dates, ranks available shifts by day, slot, distance, workload and score, reassigns before check-in | Staff enter approved availability and a member service window. Lack of coverage requires manual response |
| P1 device monitoring | Verifies gateway signature and sequence, checks device assignment, permission, time, units and member. Displays recent measurements and staleness | Pair authorized hardware and validate the gateway, sampling plan and alert rules |
| P1 exchange | Schedules four FHIR searches, checks patient binding, follows bounded same-origin pagination, deduplicates resources and queues approved conditional exports | Match patient, grant timed consent and register a compatible FHIR server. Approve each outbound chart record |
| P1 business operations | Sends approved invitation and reminder requests, creates consent-pending enrollments on conversion, tracks low stock and posts authorized receipts to inventory and payables | Sales conversion, procurement approval, supplier delivery and financial exceptions require people |

## Walk through the controls

1. Use Business → Lead with an authorized contact reference. Convert the lead. Visit the main workspace for beneficiary consent and membership. For a real connection the partner needs a private contact directory that resolves the provided reference. Decline cancels eligibility for a pending invitation.
2. Verify the provider and complete primary vetting in the main workspace. In Visits → Certify, enter three distinct references and current review evidence. Use Network → Screen. Clear appears as an action only for eligible reviewers. All four screening flags must be true. An invalid, negative or missing result never grants clearance. A cleared caregiver still needs current primary credentials and training.
3. In Network → Availability, enter a date, time block, exact service name and approved starting coordinates. Reserve slot uses that same service, member coordinates and travel radius. The pilot uses straight-line distance. It does not calculate driving times. Withdrawing a reserved slot attempts replacement. A check-in requires an approved visit location within 250 meters in deployed mode. Browser coordinates are self-reported and cannot prove physical presence.
4. In Governance → Assessment, record the reviewed risks, allergies, medication, function, emergency plan, follow-up date and protocol. The assigned provider authors the Clinical plan and signs its current version. Review plan accepts or returns it. A replacement provider should create a new assessment and plan. Then record Arrive, Finish, beneficiary confirmation and supervisor authorization in Visits. The deployed reviewer must be independent of the author.
5. In Family use agreed sponsor shares and expense voting to generate invoices. Choose Settlement → Checkout for a due invoice. Refresh to open the test payment link. Only reconciled checkout charges qualify for Release transfer. Match one invoice to one approved visit. The current pilot reserves the whole invoice, even for a smaller transfer. Review any remaining balance manually. The ledger records processor-side movements and is not a general ledger or proof of bank payout.
6. For an urgent case use Governance → Take call. A family acknowledgment is separate. The same responder can initiate a hospital or ambulance request and close with an outcome and handoff. A critical event reported after a visit can be linked to its exact receipt with Critical visit. It opens an independent quality case and suspends the matching current caregiver. Closing a response does not resolve the quality case or restore the caregiver.
7. Connections → Pair requires active sharing and wearable permission in the main workspace. Use a registered device alias. Disconnect stops new gateway readings. Clinical review accepts the timestamp from recent readings. Data older than one hour ages out of the live view. Loss of signal is indicated after three minutes. A stale indicator is not an emergency alarm.
8. Link the FHIR patient in Clinical and grant time-limited exchange permission. Start sync in Connections. Scheduled imports cover Observation, Condition, MedicationRequest and DiagnosticReport every 15, 30 or 60 minutes, subject to scheduler lag. Each query supports up to five pages and 250 records. Publish requires a selected local record, active two-way permission and approval reference. Revoking consent or stopping sync invalidates queued work before the next eligibility check. Already delivered data cannot be recalled. See CARE-DESK.md for other supported resource types and the openEHR read path.
9. Use Business → Approve purchase on an inventory item at or below its reorder point. After supplier confirmation, a different operator records physical receipt. Stock and the payable update in one transaction. Opt-in renewal and outstanding invoice reminders use generic templates and opaque references.

## Deployment configuration

Use the existing OPERATIONS.md, CARE-DESK.md and LIVE.md guides with the changes below. All deployments require an isolated PostgreSQL database, HTTPS origin, Keycloak, credential management, real counterparties and named human coverage. Use only test credentials during acceptance. Apply schema changes first to a restored staging backup. Startup creates operations, responses, devices and journals. Preserve them with the existing tenant and billing tables on rollback.

The Helm chart has separate API, family alerts, responder and partner deployments. The scheduler is Temporal by default, with CronJob as an alternative. The responder queue is independent of the five-minute business sweep. The two-second poll, 60-second first escalation and 180-second second escalation are pilot settings. Acknowledgment stops paging. A partner receipt is not confirmation that help arrived. Browser polling only updates the alert banner. Calls must be covered through a staffed local process with tested offline fallback before any live use.

The signed client role admin must also carry the matching privilege in deployed mode.

| Extra client role | Permissions |
|---|---|
| screening_reviewer | Clear verified candidates |
| clinical_reviewer | Approve or return a signed plan |
| finance_reviewer | Release a test transfer |
| responder | Accept, dispatch and close responder cases |

The operator who requests a check cannot clear it. The person who releases a transfer must differ from both the caregiver and authorizing supervisor. Restrict privileges to trained staff. These software permissions do not establish professional qualifications.

### Integration contracts

- Set AUTOMATION_TENANT to the single tenant served by these partner credentials. Set PARTNER_URL to an approved HTTPS integration gateway and PARTNER_KEY to its bearer credential. Other tenants' work remains blocked. Resume permits only blocked operations with zero attempts. Partner-specific adapters and contracts are required.
- The gateway accepts POST /v1/{kind} for screen, on_call, dispatch, outreach, remind and procure. JSON contains id, subject and fields. Idempotency-Key equals id. The partner must return the same id and a status of pending, declined or confirmed. A confirmed request includes a unique reference. Pending requests are polled by repeating the identical idempotent request. Require explicit partner agreement to those semantics. Map resident, staff, contact and destination references through an approved directory. On-call levels 0, 1 and 2 must map to staffed escalation paths.
- A screening confirmation also returns candidate matching fields.candidate, expires in YYYY-MM-DD format and checks with boolean identity, license, criminal and references. The gateway must perform and evidence these checks. The application does not itself query government registries.
- Set STRIPE_KEY to a Stripe test key and configure the existing processor settings. TEST_BENEFICIARIES is a JSON mapping from tenant to caregiver ID to registered Connect test account. The new checkout and transfer worker rejects live keys. An accepted Connect transfer is not a bank payout. Merchant onboarding, currency conversion, regulated financing, disputes, refunds, reversals, tax treatment and bank reconciliation remain launch work.
- Set FHIR_TENANT, FHIR_URL and the SMART or token settings from CARE-DESK.md. The Helm smartKeySecret mounts the signing material for API and partner work. Confirm each vendor supports the resource search and conditional-create requirements. Full conformance testing, conflict management and vendor certification are outstanding.
- DEVICE_GATEWAYS maps device IDs to objects containing tenant, member and key. Provision a separate random signing key of at least 32 characters for each device gateway. POST /telemetry accepts a JSON object with an increasing integer sequence and 1–60 final FHIR Observations. Each subject must be Patient/ followed by the internal member ID. Send X-Device, X-Sent-At in Unix seconds and X-Signature as lowercase hex HMAC-SHA256 over the timestamp, a dot, device ID, a dot and exact raw body bytes. The timestamp must be within 60 seconds and readings must satisfy the existing freshness and unit checks. Test vectors are in test_automation.py. The deployment must provision an authenticated hardware gateway and reviewed patient-specific rules before use.

### Failure handling and acceptance

Monitor the operation queue, ledger, response board, family delivery status and worker availability independently. A worker leases work before contacting a partner. The same request ID is used after a failure. Timeouts are retried with backoff. Uncertain or rejected operations go to review. Never recreate a charge, transfer or dispatch merely because a response timed out. Confirm its outcome with the counterparty first. Blocked or unconfirmed emergencies require immediate local intervention. The application does not guarantee 24/7 response.

Validate current hardware, consent, call coverage, payment routing and vendor failure modes in isolated partner sandboxes. Review stored health information, retention, encryption, privilege assignments, backup restoration, data residency and cross-border processing with accountable professionals. Load-test the serialized tenant record and bound queue growth before expanding. The software does not confer regulatory approval.

Run python -m unittest -q and python pilot.py in a clean environment. Run desk_browser_check.py, browser_check.py, family_browser_check.py and live_browser_check.py with Playwright Chromium. The Helm checks use an isolated control plane without nodes. For production acceptance require working pods, network paths, database failover, observed alerts, on-call drills and independently reconciled test transactions.
