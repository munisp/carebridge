# CareBridge Africa 0.3.0 | Live family connections

## Run the local demo

Use a clean Python 3.12 environment on a private development machine. The live demonstration creates a temporary database with fictional people and a scheduled visit. It runs for up to four hours. Use only synthetic data and a test device. The three local HTTP ports represent three identities. Do not expose them on a network.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python live_demo.py
```

1. Open http://127.0.0.1:8121 for the beneficiary. A time-limited synthetic family grant is already active. Enable wearable readings, family alerts, visit GPS and video separately.
2. Open http://127.0.0.1:8122 for the sponsor. Opt in to SMS and WhatsApp. These options simulate delivery in the demo. The dashboard distinguishes enrolment, send status and acknowledgement.
3. Open http://127.0.0.1:8123 for the assigned caregiver. The demo visit has already reached Arrived. Sharing requires a separate location prompt. Use a browser test location. Choose Stop GPS sharing before ending the visit.
4. From the beneficiary tab select SOS and confirm. The sponsor can acknowledge. Try calling between sponsor and beneficiary. Allow microphone and camera access on both sides. End the call and turn off sharing to check revocation.
5. Press Ctrl+C to close the demo. For an automated test with simulated devices, install Playwright and Chromium and run python live_browser_check.py. The normal python main.py desktop demo remains a staff console. The dedicated demo and test scripts are omitted from the deployed image.

## Operating boundaries

This build is for staged acceptance. It cannot guarantee a reading, GPS fix, message receipt, human response or emergency dispatch. The live client refreshes about every two seconds in a foreground browser. The appointment feed refreshes every five seconds. Network loss, locked screens, power management or closing the app can interrupt any feature. No native background collector or push-to-wake service is included. Do not rely on these features as the only route for urgent help. Establish local emergency and on-call procedures before deployment.

## Access and sharing

Use the identity mappings in FAMILY.md. The beneficiary must be active, have service consent and enable time-limited sharing. The team must verify each sponsor's authorization before issuing assignment claims. Only link family contacts approved by the beneficiary. All linked sponsor accounts for the same record can see the shared data. The current interface controls categories for the entire authorized family group. Separate per-recipient medical disclosure controls are not included.

A beneficiary may disable wearable, location, alerts or calls separately. Unsharing deletes the live room and cancels unsent queued notifications. It cannot retract information already seen or accepted by an external provider. Refreshes stop displaying unavailable data. Review sponsor assignments, invalidate sessions and remove channel subscriptions before changing accounts. The app stores health readings, signaling metadata and verified notification destinations in the operational database. Enable encrypted storage and backups, restricted access and appropriate deletion policies. Do not include payloads in access logs, analytics exports or public troubleshooting captures.

## Wearables and observation bridge

Use a compatible Web Bluetooth browser on HTTPS or a secure development origin. Pairing is user initiated. One direct sensor is active per tab. The beneficiary client supports standard Bluetooth Heart Rate Service measurements with 8-bit or 16-bit rates. The continuous Bluetooth Pulse Oximeter Service adapter handles the basic flags-zero PLX frame, characteristic 0x2A5F, with SFLOAT oxygen saturation and pulse. Devices with proprietary formats, additional quality fields or only spot-check support require a validated bridge. A connected browser is necessary. No native Apple Health, Health Connect, Fitbit or Garmin account connection is assumed.

An approved companion application can POST an authenticated beneficiary-scoped JSON operation to /live/{family_record_id}. Use action observe and pass an individual FHIR Observation in reading. A synthetic example follows.

```json
{
  "action": "observe",
  "reading": {
    "resourceType": "Observation",
    "status": "final",
    "subject": {"reference": "Patient/REPLACE_WITH_FAMILY_RECORD_ID"},
    "effectiveDateTime": "2026-12-12T14:00:00Z",
    "code": {"coding": [{"system": "http://loinc.org", "code": "8310-5"}]},
    "valueQuantity": {"value": 36.7, "system": "http://unitsofmeasure.org", "code": "Cel"}
  }
}
```

Use an actual fresh measurement timestamp with timezone. The illustrative timestamp is intentionally static. The bridge must map the source patient to the correct record. This is a constrained input contract, not a general FHIR server. Clinical user identity, device quality and measurement accuracy must be validated before any operational reliance.

| Measurement | LOINC | UCUM |
|---|---|---|
| Heart rate | 8867-4 | /min |
| Oxygen saturation by pulse oximetry | 59408-5 | % |
| Body temperature | 8310-5 | Cel |
| Respiratory rate | 9279-1 | /min |
| Systolic pressure | 8480-6 | mm[Hg] |
| Diastolic pressure | 8462-4 | mm[Hg] |

The service rejects future timestamps beyond five seconds, readings over two minutes old, mismatched subjects, unexpected units and out-of-order samples. It retains up to 60 recent samples per metric for at most an hour in the active view. Age is visible. Disconnecting a sensor stops collection. Disabling wearable sharing removes readings. A client-reported source label does not certify the device.

## Caregiver location

Only a currently assigned caregiver with unexpired clearance on a scheduled Lagos visit can publish location. The allowed visit states are On the way, Arrived and Visit underway. The beneficiary must first permit location sharing. The caregiver then explicitly agrees and grants browser location permission. Only the latest position, time and reported accuracy are used. Positions expire after 90 seconds. Completion, suspension, reassignment and withdrawal invalidate access. A browser can return a network-derived estimate. The feed is not proof of physical presence. Opening the optional map requires confirmation and shares coordinates with OpenStreetMap. No continuous route history is collected.

## Video

Sponsor and beneficiary may initiate a one-to-one call. The recipient must accept. Browsers negotiate WebRTC media through authenticated signaling. Camera, microphone and hang-up controls are local. No server-side recording is included. Invites expire after one minute. Answered calls have a one-hour room limit and expire after a missed heartbeat. If several authorized sponsors are online, the first accepting sponsor takes an incoming beneficiary call. Enrollment is separate from media consent.

For geographically separated networks provide ICE_SERVERS as a JSON array of RTCIceServer definitions and arrange a reliable TURN service. Use short-lived scoped relay credentials. Values are supplied to participating browsers, so never include master relay keys. Test carrier networks, restricted Wi-Fi, handover, call interruption, privacy and relay costs. Direct WebRTC connections can reveal network addresses to the peer.

## Family notifications

The default is simulation. A sponsor needs a verified E.164 phone_number and boolean phone_number_verified in their Keycloak access token. Up to eight assigned contacts may opt into either channel or both. Opt out from the same screen. Consent is checked before delivery. Keep the verified destination current. Do not use a shared phone without reviewing disclosure risk.

Manual SOS is available to the beneficiary and during an active caregiver visit. A help request without contacts remains visible in the dashboard and explicitly shows that no outbound messages were queued. Device-rule alerts require both sharing settings and a separately reviewed configuration. No clinical alarm thresholds ship with this software. For approved testing, REVIEWED_RULES uses nested keys tenant, family record ID and LOINC code. Each rule requires a review reference, until date, samples from 2 to 60, window_seconds and a below or above comparison in the listed unit. The worker looks for consecutive readings outside one bound. Duplicate same-type events are suppressed for one minute and automatic rules have a 15-minute cooldown. This is a notification rule, not diagnostic or validated clinical decision support.

For controlled delivery testing provision a Twilio account and approved senders. Supply TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, SMS_FROM and WA_FROM as applicable to the deployment, with sender numbers in E.164 form. WA_TEMPLATE_SID must identify an approved fixed WhatsApp template without variables. Suggested text is “CareBridge has an urgent family update. Open CareBridge and contact your family now.” Do not put names, medical information or coordinates in alerts. Complete destination registration, consent, unsubscribe processing and carrier checks. Set FAMILY_ALERTS=live only after approval in the deployed environment. This can cause real messages and charges. It is independent of subscription billing mode.

The chart adds a dedicated alert deployment. For a separate worker process use python alerts.py. The worker checks for new messages every second and polls the provider for delivery status. Accepted is not delivered. Delivered is not acknowledged. A family acknowledgement is recorded separately. Throttled requests retry with backoff. A send with an ambiguous result is marked unknown for manual reconciliation. Stale queued requests expire after five minutes. Provider polling stops after 30 minutes. Operational delivery rows are pruned after 30 days by the worker. There is no automatic ambulance call or guaranteed phone escalation.

## Release evidence

Forty-three automated cases passed on SQLite and PostgreSQL. Chromium used three browser identities, synthetic heart-rate and pulse-oximeter frames, a synthetic temperature observation, simulated location, fake camera and microphone, and simulated alert channels. Both participants received video frames in a local WebRTC call. Twilio requests and receipt polling were tested with mocks. Helm charts for both scheduler variants validated against Kubernetes 1.32. A disposable control plane accepted the chart with an alert worker. It contained no nodes. Physical wearables, GPS hardware, long-distance TURN, real messaging and cloud workloads remain unverified.

Technical references include the [Bluetooth Heart Rate Service](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/HRS_v1.0/out/en/index-en.html), [Bluetooth Pulse Oximeter Service](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/PLXS_v1.0.1/out/en/index-en.html), [browser geolocation](https://developer.mozilla.org/en-US/docs/Web/API/Geolocation/watchPosition), [Twilio WhatsApp](https://www.twilio.com/docs/whatsapp) and [Twilio emergency-use limitations](https://help.twilio.com/articles/223134327-Can-I-use-Twilio-SMS-messaging-for-emergency-purposes).
