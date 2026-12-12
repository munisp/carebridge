# CareBridge Africa 0.4.0 • Pilot guide

Use fictional records and test accounts. A successful local run demonstrates the software workflow. It does not establish clinical safety, identity, licensing, privacy compliance or real payment settlement.

## Start on a clean machine

Use Python 3.12. Run these commands inside the extracted carebridge-africa directory.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
DB=pilot.db python main.py
```

Open [Care desk](http://127.0.0.1:8113/desk.html) or [Visits and monitoring](http://127.0.0.1:8113/). The loopback demo combines roles for walkthroughs. Keep the demo private. Use a fresh DB filename to reset synthetic data. The dedicated three-session live demo runs separately with python live_demo.py as described in LIVE.md. The Go gateway and Rust fee calculator build with make build. The Python demo works without either executable.

Use the included bundle for a repository with history. From the extraction directory, run `git clone carebridge-africa.bundle carebridge-dev`. This is a separate CareBridge repository with no published remote.

## Walk through a visit

1. Select Family 103 in Visits. Confirm its booking for today in Lagos and enter a fictional booking reference.
2. Open Care desk, select the same member and choose Clinical → Plan. Complete every care area. Use “Reviewed, no action” only where appropriate. A signed care plan and trained human supervision remain operational prerequisites.
3. In Visits → Certify, select Demo Clinic 0. Supply three different comma-separated references, dates for all seven completed reviews and an evidence reference. For a test use today's dates. Review windows are 12 months for background, first aid and privacy, six for competency and safeguarding, three for field audit and one for performance. Primary credential expiry can shorten the window. This stores staff attestations. No external agency checks a person automatically.
4. Choose Arrive. Use synthetic coordinates and an identity reference in the demo. The browser GPS helper requires permission. Finish collects completed tasks, exceptions and evidence. Only the checked-in actor can finish. GPS, identity and evidence references alone do not prove presence.
5. Choose Confirm visit and Dispute. In Quality, acknowledge the case, assign an owner, document investigation and correction, and resolve. Return to Confirm visit for a fresh decision. Only after acceptance and clearance of all open cases can an administrator authorize an amount. The receipt appears in Visit receipts. No funds move. An unresolved critical case requires safeguarding escalation outside the app.
6. Choose Visits → Audit using the receipt. A corrective finding opens a case. Choose Quality → Score to enter nine reviewed inputs from 0 to 100. Completion contributes 20%, medication, patient and supervisor scores each contribute 15%, attendance and family each contribute 10%, and training, reporting and communication each contribute 5%. Bands start at 95, 90, 85 and 75. Below 75 suspends the caregiver. A critical incident suspends the currently linked caregiver and places the current home on admissions hold regardless of score. Investigate before restoring credentials or reinspection.
7. Review agent drafts under Agents on the main page. Jobs are generated from state changes and scheduler sweeps. They suggest follow-up for missed reviews, open cases, incomplete coverage, outstanding invoices, staffing, inventory and inspection deadlines. Staff must act on drafts. The two-hour acknowledgment and 48-hour resolution timers flag overdue work on sweeps. They do not guarantee a response.

## Family membership and installments

| Tier | USD per base period | Members including primary | Visit requests per member | Nurse review prompt |
|---|---:|---:|---:|---|
| Essential | 29 | 1 | 1 | — |
| Standard | 59 | 1 | 2 | — |
| Premium | 99 | 1 | 4 | 30 days |
| Gold | 199 | 2 | 8 | 14 days |
| Platinum | 399 | 2 | 16 | 7 days |
| Concierge | 799 | 4 | 32 | 7 days |

Prices and review schedules are pilot assumptions. Executive remains a legacy Gold-equivalent price. Premium alternatives are USD 285, 550 and 999 with 12, 24 and 48 requests. The demo uses 30, 90, 180 and 365 days. Stripe receipt periods govern authenticated renewals. Configure a separate recurring test price for each PRICE_ setting including legacy Executive. A purchase does not supply actual personnel, equipment, insurance or on-call capacity. Video, sharing and monitoring still follow their existing permission rules. Higher-tier amenities and add-on pricing are not automatically provisioned.

Enroll a dependent under the same sponsor alias, obtain separate consent and leave payment pending. On the active primary choose Family → Cover, select the dependent and supply authorization. Existing contracts require separate review. The primary's term controls access without a second fee. Verify identities and household membership independently before linking. Each member keeps separate authorization.

For shared costs, add five pledges of 20% with different sponsor identity subjects, then propose USD 3,000, deposit 600, 12 months and an approved agreement reference. Use 0 months and deposit 0 for an immediate invoice. In demo select each voter. In authenticated mode the signed subject determines the vote. A single No declines the proposal. Unanimous Yes produces five USD 120 deposit invoices and 60 USD 40 installments. Amounts are stored in cents and month-end dates clamp to the last valid day. The extra cent in the automated test checks rounding. Pledge edits after commitment require operator intervention.

Use Receipt for manual documentary reconciliation of a whole invoice. For an existing external USD payment, the merchant must use cb- followed by the invoice ID as the transaction reference. Verify payment checks the processor status, currency, reference and exact amount for the configured tenant. Paystack and Flutterwave adapters perform verification only. The app does not originate a loan, hold savings, charge an installment automatically, handle partial refunds or disburse caregiver payments. A licensed partner must supply any financing and actual collection arrangements.

Secondary sponsors see their own financial records. Share updates grants a named pledged sponsor limited visit status for up to 90 days. Revoke updates removes that grant. Primary sharing and live permissions are controlled from Visits. No sponsor receives the clinical chart through the desk.

## Clinical exchange and home operations

Record the patient match and authorization evidence with Link. A beneficiary selects Allow exchange, direction and expiry. Stop exchange blocks future transfers. For a local example use Document with this synthetic observation after linking patient p1.

```json
{"resourceType":"Observation","status":"final","code":{"text":"Synthetic fixture only"},"subject":{"reference":"Patient/p1"},"valueString":"Test"}
```

Authenticated assigned providers can import one FHIR search page at a time or export a selected local resource using conditional create. The connector rejects paginated results, mismatched primary patient references and contained records. Patient and Consent exports are disabled. Local notes and wearable readings do not automatically write to a clinical system. A separate Link EHR action binds a UUID for retrieving an openEHR composition. Provider review, full profile validation, terminology mapping, reconciliation, audit of secondary references, vendor-specific onboarding and independent patient matching remain necessary. Do not enable with production data. Orders reference externally signed instructions. No prescription is issued.

In Living → Register, enter a home, its model, care capabilities, inspection evidence and expiry. Search listings by city or specialty. Monthly USD rates are 400 independent, 700 assisted, 1,000 premium, 1,500 skilled and 2,500 luxury. Select a member with a plan and admit into an available numbered bed. Staff can record shifts with explicit timezone offsets, rounds, nutrition, activities and inventory. Record a signed order in Clinical before documenting Given, Held, Declined or Missed in Medication record. Use a scheduled time with offset on the current Lagos date. Exceptions open cases. The register is for documentation only and has no dose, interaction or clinical decision checks. Use Rent with YYYY-MM once per resident-month. Transfer frees the old bed. Discharge records the handoff. Procurement records received items and cost, without sending a purchase order. Reviews are shared across the tenant, so exclude personal information.

## Authenticated deployment

Use OPERATIONS.md and LIVE.md for infrastructure. Set chart image to the actual built image digest, hostname, runtimeSecret and TLS. Update secrets before rollout. For Keycloak use tenant, sub and the carebridge-africa client roles. Beneficiary and primary sponsor assignments are member IDs. Provider and caregiver assignments are provider and caregiver IDs and require an active linked booking. The facility role has a single home ID assignment with access through /desk.html only. Administrators handle admissions, credentials, case management and finance. An operator or reader does not receive admin access to the care desk. The demo identity must never be exposed publicly.

- For FHIR set FHIR_TENANT and FHIR_URL and either FHIR_TOKEN or the SMART_CLIENT_ID, SMART_TOKEN_URL, SMART_SCOPES, SMART_KEY_ID and SMART_KEY_FILE settings. The chart's smartKeySecret mounts the signing key under /run/smart on the API. Register the corresponding public key with the test server. The server must support RS384 backend credentials, patient search and conditional create for exported types. Verify each resource type against partner capabilities.
- For openEHR set OPENEHR_TENANT, OPENEHR_URL ending with the REST v1 base and OPENEHR_TOKEN. For payment verification set PAYMENT_TENANT and the processor's test key. Loopback HTTP demo blocks remote desk requests. Partner URLs and keys are server-controlled.
- All desk changes use POST /desk with a fresh Idempotency-Key and JSON containing rev, action and fields. Include the selected member ID as fields.id. GET /desk supplies the current revision, permitted forms and filtered records. Refresh after a revision conflict. Writes share the tenant transaction, event log and agent scheduling. The current design serializes each tenant and performs remote requests inside that transaction. Replace this with bounded asynchronous exchange, partitioned records, durable idempotency and independent audit storage before scaling.
- Run python -m unittest -q in an isolated environment. Browser checks need Playwright and a Chromium executable in CHROME_BIN. Use desk_browser_check.py, browser_check.py, family_browser_check.py and live_browser_check.py individually. Never point test scripts at a live database.

## Mobile profiles

Inside mobile run npm ci, then set APP_ROLE to Family, Companion, Caregiver, Clinical or Living. Set CARE_ORIGIN and LOGIN_ORIGIN to the exact HTTPS origins without trailing slashes. Set LOCAL_SUPPORT to a reviewed local number in international format. Run npm start for development or npm run bundle for both JS targets. Each role has its own bundle identifier. The WebView uses the same OIDC session and server authorization as the web desk. A role selection cannot grant privileges. Companion has five navigation language variants, speech output, a local 09:00 reminder and a dialer shortcut. This does not translate the whole chart or dispatch an emergency service.

Before distribution test native permissions, camera and microphone access, GPS, BLE compatibility, login redirects, external payment handoff, device loss, local notification behavior and accessibility on real hardware. The client restricts in-app navigation to application and login origins. Use a supported desktop browser for hosted checkout during the pilot. Full offline charts, signed installers, app-store distribution, verified background monitoring and clinical emergency coverage remain outside this release.
