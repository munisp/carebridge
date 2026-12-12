# CareBridge Africa 0.7.0 | Production readiness

**Decision — NO-GO for real patients or money.** This release supports synthetic staging. A successful deployment or payment simulation cannot establish clinical coverage, provider acceptance or settlement. The first live rollout should be one supervised service area with a staffed local response roster. Keep the other companies in separate repositories.

## What happens to a visit

1. APISIX routes HTTPS to the API service. The Go gateway forwards to Python. The application uses Keycloak identity, workspace and role claims. The Rust rules executable supports the existing scoring path. Clinician approval and emergency decisions stay with people.
2. When a workspace action commits through main.change, PostgreSQL records its revision, event and delivery rows in one transaction. A rollback removes all three. A financial entry creates its own ledger delivery in logistics.post. Device telemetry, messaging and processor callbacks have separate paths. The event stream is a subset of operations.
3. The outbox claims work by destination, sends outside the transaction and records each result. Direct Kafka and Dapr are alternative publishers. Redis, OpenSearch and the ledger can progress independently. Care continues to read authoritative SQL state.
4. Temporal runs scheduled business work. Dedicated partner, family alert and responder processes handle their own queues. Emergency handling must have a local, staffed fallback even when the entire platform is unavailable.

## Integration inventory and evidence

| Component | Connection in this release | Evidence and limits |
|---|---|---|
| PostgreSQL | Workspace records, actions, journals, jobs, destination leases, retries and heartbeats. SQLite is for local exercises. | Tested on disposable PostgreSQL. No HA, restore or peak load result. |
| Temporal | worker.py serve starts or joins the carebridge-africa-operations workflow. A sweep activity is followed by a five-minute sleep. The workflow continues as new after 100 cycles. An exhausted activity logs failure and the next cycle remains scheduled. | Development server completed a real sweep and produced review work. This is one operations loop. Individual care journeys use database state. |
| Kafka | Direct producer uses acknowledgment from all in-sync replicas and idempotent production. Topic carebridge-africa uses a stable workspace hash as key. | Kafka 3.9.1 consumed direct and Dapr messages in order on one local broker. Cluster replication, credentials and failover remain untested. |
| Dapr | Dedicated outbox calls the local HTTP publish API on component bus. DAPR_PORT suppresses direct Kafka. Staging config uses a scoped Kafka component and secret references. | Local daprd published to Kafka. Local tests used disposable plaintext connections. Validate the deployed TLS, SASL and injection settings. |
| Redis | A Lua update writes the latest event per workspace for one hour and rejects older revisions. | Verified on local Redis. It is a projection only. No clinical reads, locks or entitlement decisions depend on it. |
| TigerBeetle | ledger_bridge.py maps tenant accounts and journal IDs to deterministic IDs. It verifies account mappings, amount, debit, credit and transfer ID after posting. | SDK objects with simulated server responses passed replay and mismatch checks. Server startup was blocked here by unavailable io_uring. SQL remains the ledger of record. No payment is initiated. |
| APISIX, Kubernetes | Helm renders standard Ingress or ApisixRoute and ApisixTls with HTTPS redirect and request IDs. Deployments include API, Temporal worker, partners, alerts, responder and optional outbox. | Six combinations validated against Kubernetes 1.32 and applicable CRD schemas. No cluster install, DNS, certificate or gateway traffic test. The chart deploys application roles and routes. Provision infrastructure separately. |
| Keycloak | Browser login, OIDC token validation, tenant and assignment checks in access.py and main.py. | Validate a real realm with separate family, facility, provider and review accounts. Check revocation, logout and loss of assignment. |
| OpenSearch, Fluvio | Optional HTTPS document PUT by event ID and optional command-line producer. | No live test. Fluvio needs an additional configured binary. Leave disabled unless a consumer requires it. |
| Mojaloop, Stripe | Mojaloop request preview only. Stripe subscription and separate care payment flows have different gates. | No Mojaloop settlement. Care checkout and caregiver transfers accept Stripe test keys only. A live subscription key cannot complete that path. |
| EHR, device and family | SMART or bearer FHIR import and approved conditional export, openEHR adapter, signed gateway observations, consent-controlled family view, location, WebRTC and Twilio alert paths. | No hospital acceptance, wearable fleet, TURN field test or carrier receipt evidence. A FHIR slot lookup alone never confirms a booking. |
| Analytics | lake/activity.py reads daily action counts per approved workspace into Delta Lake. DataFusion builds daily Parquet totals. lake/run.py computes weighted distances from approved aggregate points. | Verified repeated synthetic database export and sample geospatial batch. Flink SQL, Spark/Sedona job and optional Ray are separate assets without a running distributed pipeline. |
| Security and costs | OpenAppSec, Wazuh, OpenCTI and Kubecost require platform owners and separate installation. | No deployed integration or operational evidence for these products. |
| AI and mobile | Existing agent tasks, review queues, mobile source and responsive desk. | No clinical autonomy. Validate model data boundaries, quality and escalation. Browser checks do not certify native builds, offline sync or background location. |

## Release gates

| Priority and owner | Required outcome before widening access |
|---|---|
| P0 clinical director and local operations | Sign protocols, individual care plan review rules and escalation targets. Verify caregiver credentials against primary sources and expiry. Staff backup responders and adult-home shift handovers. Drill a missed visit, unreachable family, device outage, location withdrawal and failed carrier delivery through documented closure. |
| P0 finance | Separate subscription and care processor configurations. Implement approved live merchant onboarding, beneficiary checks, country and currency support, duplicate prevention, refunds, disputes, reversals, failed transfers and daily reconciliation against processor statements. Require independent release of exceptions. Do not remove test restrictions as a shortcut. |
| P0 data and clinical partners | Prove patient matching, authorization, consent withdrawal, provider results, duplicate imports and chart write-back with each partner. Test actual devices, WhatsApp templates, SMS delivery reports and video under poor network conditions. Preserve a phone-based service fallback. |
| P0 privacy and identity | Obtain jurisdiction-specific legal and clinical reviews for US sponsors and Nigerian delivery. Document access, cross-border data flows, consent, retention, audit retention, deletion, incident response and vendor agreements. Validate separate access for family members and adult homes. |
| P0 platform and reliability | Build and sign an immutable image. Separate secrets by role, restrict network access, verify Dapr identity and APISIX ingress, run independent security review, restore a backup and rehearse failed upgrades. Set recovery targets and staffed paging for stale workers, delayed incidents, queue backlog and financial mismatches. |
| P1 before scale | Benchmark hot workspace updates, split large workspace JSON records where needed, add versioned migrations, retention and archival. Test regional failover, native mobile releases and accessibility. Run a limited supervised cohort with measured care quality, unit economics and exception rates before expanding. |

The example evidence file requires an owner, reference and ISO expiry date for each area. Keep evidence in a controlled system and store only non-sensitive references. The report checks presence and expiry. A reviewer must validate the actual evidence. A hard software blocker keeps this release at NO-GO even with complete references. The release script can deploy staging independently of the report.

## Reproduce checks

Run from the project root in a clean Python 3.12 environment. Install Go and Rust to rebuild the binaries.

```sh
python -m pip install -r requirements.txt -r optional.txt
make build
python -m unittest -q
python pilot.py
python broker_check.py
python lake/run.py
helm lint chart -f deploy/staging.yaml
python readiness.py
```

The last command deliberately exits 2 on NO-GO. For a browser test install Playwright and Chromium and run python desk_browser_check.py. For the isolated Linux integration run, place initdb, postgres, temporal, redis-server, Java 21 and daprd on PATH. Set KAFKA_HOME to an extracted Kafka 3.9.1 distribution. Use a non-root account on a disposable host without external services or secrets. Run deploy/stack-check.sh. It uses local development services, clears app configuration, exercises PostgreSQL and Temporal, runs tests and checks both event paths plus repeated aggregate export. It deletes temporary service data on exit.

Run deploy/ledger-check.sh separately on a disposable host supporting TigerBeetle 0.18.1 with the corresponding binary on PATH. It creates a temporary development replica, posts a synthetic entry twice and verifies readback. A passing result is still required. Repeat reconciliation under failover on an approved staging cluster.

## Configure staging

1. Provision a dedicated namespace named carebridge-africa, isolated PostgreSQL, Keycloak, Temporal namespace, Kafka topic, Redis, APISIX ingress controller and Dapr runtime. If using the full profile, install the APISIX v2 route and TLS CRDs and Dapr Component CRD. The network policy assumes ingress-apisix as the gateway namespace. Confirm the injector can supply the required workload identity with this cluster's service account settings.
2. Populate carebridge-africa-runtime from deploy/settings.example through a secret manager. Use synthetic identities and test merchants. Keep family delivery simulated. Set TEMPORAL_TLS=1, REDIS_URL with rediss, and provide a separate carebridge-kafka secret with brokers, username and password for the Dapr profile. Set smartKeySecret in a private values override for SMART, with SMART_KEY_FILE matching its file under /run/smart. Install the certificate as carebridge-africa-tls.
3. Choose deploy/staging.yaml for Dapr and APISIX CRDs. For direct Kafka keep dapr false, enable outbox, set KAFKA and TLS KAFKA_OPTIONS. Use one scheduler. On switching to cron, stop the existing Temporal workflow and verify there are no competing sweeps. Drain old destinations before switching publishers.
4. For ledger replication use a dedicated USD cents ledger and positive TB_CLUSTER_ID, TB_LEDGER and TB_ADDRESSES. Provision accounts using the mapping in ledger_bridge.py or explicitly permit creation in staging with TB_CREATE_ACCOUNTS=yes. Review historical entries before setting TB_BACKFILL=yes. Run python integrations.py reconcile for AUTOMATION_TENANT. This checks local entries against remote transfers, without detecting all remote-only entries or reconciling bank balances.
5. Export CONTEXT, HOST and IMAGE in the release environment. Use a registry image pinned by sha256 digest. The following commands first validate and then deploy to the selected staging context. Inspect the output before deployment.

```sh
export VALUES=deploy/staging.yaml
deploy/release.sh validate
deploy/release.sh deploy
```

6. Exercise login, consent, enrollment, review, simulated payment, delivery failures and recovery. Run python readiness.py --runtime --evidence /path/to/evidence.json with the same deployment settings and read-only database access. The /ready endpoint checks database connectivity only. Stop enrollment on unresolved safety or ledger issues. Preserve event and audit history and reconcile pending operations before resuming. A Helm rollback cannot reverse external effects.

## Operator procedure

Open Infrastructure and delivery status in the care desk as an admin. GET /integration-status reports workspace totals, failed deliveries and service-wide heartbeat timestamps. A fresh heartbeat shows a loop ran. It does not prove remote delivery. Watch for review items and stale cycles independently.

Each enabled destination receives a delivery row at commit. Previously unsent events without delivery rows are staged at startup. Previously sent events are excluded. Delivery is at least once. Deduplicate by event ID and handle late revisions. Event metadata is limited to id, action, at, rev and a hashed workspace. Treat this as sensitive pseudonymous data. The consumer must never infer a complete clinical record from this stream.

A worker can reclaim a lease after 75 seconds. After eight failed sends the row enters review, blocking later revisions for that workspace and destination. Check the remote system and resolve the root cause. An authenticated operator with both admin and operations_reviewer can enter an incident ticket and retry the affected delivery. POST /integration-retry records the actor and ticket. It cannot authorize a caregiver payment. Never reissue a payment because of a failed journal mirror.

Run python lake/activity.py /approved/workspace-specific-directory with AUTOMATION_TENANT and DATABASE_URL in a controlled analytics environment. Each run replaces the snapshot in that directory. Do not mix tenants or concurrent writers there. Protect historical Delta files and restrict small counts. No patient identifiers or GPS points are needed for this report.

## Reference documentation

[TigerBeetle Python client](https://docs.tigerbeetle.com/coding/clients/python/) · [Dapr Kafka component](https://docs.dapr.io/reference/components-reference/supported-pubsub/setup-apache-kafka/) · [APISIX Ingress](https://apisix.apache.org/docs/ingress-controller/) · [Temporal Python](https://docs.temporal.io/develop/python)
