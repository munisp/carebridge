# CareBridge Africa | Family updates and caregiver assurance

## Experience for a sponsor abroad

A beneficiary can choose whether their assigned sponsor sees check-ins. When enabled, the sponsor dashboard refreshes every five seconds while open and immediately when the tab becomes visible. It shows new beneficiary updates, the current visit date, caregiver status, the source of each event and the time in the browser's locale and Lagos. The feed clears on a failed refresh and reconnects. This is an online activity feed. Background tabs and slow connections can delay delivery. The optional live panel adds visit GPS, wearable readings, video and urgent notifications. See [LIVE.md](LIVE.md) for limitations.

A beneficiary can select Checked in, Please call me or Request coordinator follow-up. A caregiver can report On the way, Arrived, Visit underway, Visit ended or Unable to reach family on the scheduled Nigerian day. A coordinator records completion independently. Updates are human reports and are not proof of presence. The sponsor sees the most recent 30 shared events. Calls and urgent responses are handled by people. Opted-in contacts may receive SMS and WhatsApp alerts when messaging is configured. Keep the dashboard open for the live feed.

## Consent and access

The identity administrator must independently verify identity, relationship and beneficiary authorization before linking a sponsor. Use a single external client role per account and the noneditable assignment claim. Beneficiary and sponsor use the family record ID. Provider uses the organization ID. Caregiver uses the individual review ID shown after approval. A staff role must never be combined with an external role. This release supports one family per external account and one current caregiver per provider. Before changing the sponsor, end sharing, invalidate previous assignments and sessions and collect new consent. Identity proofing is external.

Service consent and family sharing are separate. A sponsor can manage the assigned subscription without seeing visit details. The beneficiary enters the sponsor alias, accepts the disclosure and picks an end date within 90 days. Updates begin at that point. Stopping sharing hides the feed on the next successful refresh, independent of membership cancellation. Renewing sharing excludes old activity. A new grant can reveal the current booking and caregiver. Revocation cannot erase information previously seen or copied. Do not use the alias confirmation in place of identity verification.

## How vetting works

1. Network staff verify the organization, operating authority and service agreement. No caregiver is cleared merely by working for a registered clinic.
2. A trained reviewer inspects the individual’s identity match, appropriate background screening, references and professional credentials. Check original sources, permitted scope, validity and discrepancies. Use the applicable professional council or issuing authority. Obtain appropriate permissions. Keep original evidence in a restricted review system.
3. An administrator records four distinct evidence references, a public display name, role, review attestation and the earliest expiry date with a maximum interval of one year. The platform enforces completeness, timing and assignment. It cannot independently prove the accuracy of entered reference numbers. No official screening or licensing service has been connected.
4. A sponsor sees only the recorded check categories, review date, expiration, public name, role and provider during a shared open visit. Supporting documents and reference numbers are withheld. Suspension or expiry removes the clearance, blocks visit progression and puts the case on hold. Review the replacement before reassigning. Reissue the caregiver identity assignment on each replacement.
5. For a failed check, suspend immediately, contact affected households through verified channels, reconcile scheduled visits, investigate complaints and document clearance or removal. Review record freshness and adverse reports daily. A recorded review does not guarantee personal safety.

## Try the workflow

Start the demo with a fresh local database. The first synthetic family has sharing enabled. Confirm today’s date in Lagos, record arrival, select Please call me and stop sharing. Select a demo clinic to suspend a caregiver or record a new review. Run python family_browser_check.py in a clean demo environment with Playwright and Chromium installed to repeat the two-session test. It signs fixture identities locally and uses a simulated active subscription.

The accompanying launch plan and financial model are earlier planning assumptions. This release adds the family feed and role views, but pricing does not include a quoted background-check vendor or 24-hour response team. Budget those separately before making promises.
