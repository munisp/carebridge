# CareBridge Africa 0.6.0 | Supervisor guide

**Release status • synthetic pilot.** The application automates routine work and reserves high-impact decisions for identified people. The release includes an administrator review queue, an action log, responder handoffs and controls for stopping caregiver transfers. It does not provide live clinical coverage, emergency response or banking services.

## Run the exercise

Extract the archive and open the carebridge-africa directory in a clean Python 3.12 environment.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python pilot.py --serve
```

Open [Care desk](http://127.0.0.1:8113/desk.html), choose Journey member and open Decision log. The exercise enrolls a family, screens a caregiver, schedules care, records clinical review, completes a visit, tests a financial hold and runs a critical incident drill. Review the release, hold, lift and reapproval entries. The final queue can be empty because the exercise closes its cases. Exit to discard the temporary database.

For hands-on practice, run `DB=practice.db SIMULATE_OPERATIONS=yes python main.py` in a clean local environment. Select a family, choose Oversight and place a transfer hold with a fictional reason. Use the resulting queue row to open the lift action. The demo deliberately allows one operator to exercise multiple roles. Separate authenticated identities are required to validate actual approval segregation. Never expose the demo, reuse its data for service delivery or connect it to real customers.

## Daily workflow

1. The **Open** view combines pending assessments, caregiver checks, visit evidence, safeguarding cases, urgent calls, held transfers and partner exceptions. Emergency cases and overdue reviews surface first. Use **Available to me** to filter by role and ownership. Select an action to open the related form with the member and relevant record selected. Inspect the evidence before submitting. The server rechecks the conditions on submission.
2. The urgent banner polls every ten seconds while the staff desk is open. Refresh to retrieve current work and ownership after another person acts. A revision conflict requires refreshing and checking the evidence again. Keep a staffed escalation channel independent of this browser.
3. **Decision log** shows the latest 100 recorded actions for the tenant, with revision, time, actor, authority, subject, target and selected outcome details. Full decision rows persist in the database. The log records successful covered actions. It is not a complete access log, a tamper-proof archive or a substitute for clinical documentation. Keep personal information out of operational reference fields.
4. **Review exception** records findings and evidence for an unresolved partner operation. It removes the item from the unreviewed list without changing the underlying operation to successful or sending it again. Confirm the actual outcome with the partner, document remediation separately and reconcile the affected record before allowing further action.

## Identity assignments

Configure the existing Keycloak tenant, subject and client roles. Each staff permission below is additional to admin. Assign only the permissions needed for a person's duties. Admin alone can place a protective payment hold. These roles govern actions. The underlying administrative dashboard remains tenant-wide, so validate minimum-necessary access before any real data use.

| Additional role | Authority | Required separation |
|---|---|---|
| clinical_reviewer | Approve or return a signed plan | Different from the author. A new plan invalidates approval. An expired assessment cannot be approved. |
| screening_reviewer | Clear verified screening | Different from the person requesting the checks |
| quality_reviewer | Approve visit evidence and caregiver amount | Different from the visit worker. Beneficiary acceptance and resolution of open issues are required. |
| safeguarding_reviewer | Acknowledge and resolve cases | Reporter cannot resolve. Critical closure also requires a different person from the acknowledger and no open response for that member. |
| responder | Take responsibility, coordinate a dispatch, hand off and close | Only the current owner may initiate a handoff or close. The named recipient must accept. |
| finance_reviewer | Record manual receipts, approve purchases, release test transfers, lift holds and reapprove held transfers | The transfer releaser must differ from worker and visit approver. See the additional hold rules below. |
| inventory_reviewer | Confirm physical receipt | Different from the purchase approver |
| operations_reviewer | Record partner exception investigation | No permission to reissue or settle a payment through exception review |

Beneficiaries, family sponsors, caregivers, facilities and providers cannot access the administrator queue or decision history. The provider's clinical work and beneficiary's visit confirmation remain in their assigned views.

## Emergency ownership

- Take call assigns a named responder. Family acknowledgment remains independent. Offer handoff requires the incoming responder's exact identity subject and a reason. The current owner stays accountable until the named recipient accepts. Only the current owner may withdraw an offer. A pending offer blocks closure. Coordinate directly with the recipient outside the app, particularly if an account is unavailable.
- Close call requires a handoff and outcome. When a dispatch was requested, every such request must have partner confirmation before normal closure. Confirmation proves receipt of a request only. Verify actual assistance directly.
- If a request remains unconfirmed, use local emergency procedures immediately. Fallback close requires the responsible responder to document the independently verified offline reference, handoff and outcome. It cancels unattempted queued requests and flags attempted pending requests for review. It cannot recall a dispatch already sent. Never use this action to clear the queue without confirming the outcome.
- Quality investigations are separate. Closing a response leaves the critical investigation open and does not reinstate a suspended caregiver.

## Financial controls

1. Place a member-specific hold using Hold transfers. New visit payment approvals and releases are blocked. Unattempted queued or blocked caregiver transfers move to held. A hold cannot reverse settled transfers, recall in-flight work, cancel subscriptions or stop incoming checkout payments.
2. Resolve the member's outstanding calls and investigations. A finance reviewer who did not place the hold may lift it. Existing transfers remain held.
3. Review the exact amount, destination, source and receipt. Restore transfer returns a recent, never-attempted item to the queue with its original identifier. The reviewer must differ from the worker, visit approver and original transfer releaser. An item aged 23 hours or more cannot be restored automatically. Check older and uncertain transactions manually with the processor before any further action.
4. Check the settlement reference and journal independently. The transfer integration remains restricted to Stripe test mode. No payout or dispatch is sent by the offline walkthrough.

## Deployment and acceptance

Use AUTOMATION.md for the worker, payment, gateway and partner contracts. This release adds four tables at startup — decisions, payout_holds, handoffs and exception_reviews. Include these in staging backups and recovery tests. Deploy matching API and worker versions together with outgoing work paused during the upgrade. Older workers do not enforce the new hold checks.

Run `python -m unittest -q`, `python pilot.py` and the browser scripts with Chromium and Playwright. The HTTP tests inject identities to exercise different people and roles. Repeat the tests with a real staging identity realm, customer-approved clinical policies, staffed responders, processors and partner sandboxes. Test responder loss, offline fallback, approval segregation and in-flight reconciliation. Production release requires an accountable clinical lead, privacy and security review, independent audit retention, validated operating procedures, hardware tests and a functioning monitored cluster.
