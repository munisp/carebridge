# Private deployment and verification

This repository is independent. Use a separate database, namespace, Keycloak client, signing audience, event topics and data retention policy for each business. Never mix development and operational data. Each API currently serializes one workspace into one row, with an event inserted in the same transaction. This is suitable for small trials. Before scaling, normalize records, add migrations, row isolation, tenant-specific encryption, paging and point-in-time recovery. Load-test latency with representative document sizes. Local Rust subprocess calls also need batching before high volume.

## What ran locally

Python 3.12 with SQLite, Go 1.24 proxy, Rust 1.85 compiled calculation, Chromium form workflow through Gunicorn, PostgreSQL 16 initialization and read smoke check, unit tests and synthetic Parquet → Delta → DataFusion output. The CI workflow, container build, distributed services, hosted identity, sandbox transfers, cluster manifests and external APIs have not been validated against live services.

## Run modes

1. Default demo binds the Python application to loopback. It grants full operator privileges to anyone with local access. Use synthetic data only. Delete the development database only when you intend to erase the trial.
2. For a private integration environment provision an empty PostgreSQL database and a Keycloak realm. Set MODE=pilot, DATABASE_URL and OIDC_ISSUER (realm URL without trailing slash). Use a verified TLS database connection. The expected RS256 access token has audience carebridge-africa, subject, expiry, an administrator-controlled tenant string and resource_access.carebridge-africa.roles. Role reader can view and export the workspace, operator also changes standard records and admin can run all approvals. This is an internal console. No consumer access, record-level sharing, mandatory two-person control or subscriber checkout is implemented. The browser accepts an access token in memory. Replace with a reviewed interactive sign-in flow before external testing.
3. Run make build and sh start.sh in a virtual environment. The Go listener defaults to 127.0.0.1:8113 and routes to Gunicorn on 8099. Only one such pair per host network namespace. Containers isolate that port. In a second process run python main.py sweep on a schedule. The simpler python main.py includes its own periodic loop. Do not expose the development server.
4. Build with docker build -t carebridge-africa:pilot . and distribute to a private registry. Replace image references. In a dedicated namespace provision a secret named carebridge-africa-runtime with the above values. Apply deploy/app.yaml for the service and periodic job, then validate the API with two isolated test tenants. The health path indicates process availability only. Configure network policy, TLS, managed backups and authenticated ingress first. Test restore into a separate namespace before committing pilot records.
5. Before publishing use a private GitHub repository and configure branch review and environment protections. A fresh Git clone from the supplied bundle restores main. The workflow builds and tests locally without cloud credentials. No remote is configured.

## Optional integrations and boundaries

| Component | Implementation and next verification |
|---|---|
| Kafka | Set KAFKA to internal test brokers. Run python integrations.py per batch. It publishes at most 100 committed events by ID. Enable broker authentication and TLS before real use. Delivery is at least once. Deduplicate by event ID. |
| Dapr | deploy/edge.yaml contains a lab-only Kafka pubsub component. Set DAPR_PORT=3500 when a sidecar is present and KAFKA is set. Use raw payload delivery for the Flink SQL schema or unwrap CloudEvents first. Replace unsecured lab configuration before any shared environment. |
| Temporal | Set TEMPORAL to a test server address. Run python worker.py and once run python worker.py start. This starts a durable five-minute sweep with optional event publishing. Disable the equivalent CronJob when active. deploy/worker.yaml runs direct Kafka mode. For a private cluster add TLS credentials and alert on workflow failure. |
| APISIX and open-appsec | Edge manifest defines host routing and throttling. Replace the invalid hostname. Install a compatible open-appsec attachment and managed policy separately, initially in review mode. Validate normal form traffic and uploads before enforcement. No enforcement is bundled. |
| Redis and OpenSearch | REDIS_URL stores a one-hour latest-event cache. OPENSEARCH receives a metadata document keyed by event ID. Supply restricted private services and approved credentials through the deployment layer. Neither is the record of truth. |
| Fluvio | Optional FLUVIO=1 invokes an installed and configured fluvio CLI for a second metadata stream. Provision a topic named carebridge-africa. The CLI is not in the app image. Skip when duplicate streams add no value. |
| Wazuh, OpenCTI, Kubecost | Platform operations responsibilities. Ship restricted JSON operational logs to Wazuh, review threat intelligence in OpenCTI under an approved sharing policy, and allocate Kubecost spend by namespace and app label. No agent, threat feed or billing integration is installed. Exclude business payloads. |
| Mojaloop | integrations.payment_intent builds a USD test payload. preview_sdk targets a localhost scheme adapter on 4001 only. Use fictional test participants. A transfer request alone does not establish settlement. |
| TigerBeetle | mirror_test_entry requires a test cluster on loopback port 3000 with ledger 1 accounts already created. Duplicate references use a deterministic transfer ID. This function is separate from the simulated UI. Reconcile the processor, bank and ledger, including reversals, before considering live use. |

The distributed dependencies are not required by the local demo. Before connecting any services, benchmark the simplest deployment first. Back up the database, pause writers on inconsistencies, restore to a fresh instance, compare row revisions and event IDs, and resume only after reconciliation. Never use the JSON view export as a full backup.

## Analytics

Run pip install -r optional.txt followed by make lake. Replace lake/example.csv with approved aggregate points using the same header. Coordinates use WGS84 decimal degrees. Volume is a count. The bronze file stores input, silver adds great-circle distance to the assigned hub and gold reports weighted distances and volumes over 25 km. Straight-line distance does not represent travel time. The sample overwrites prior output and is isolated from transaction data.

For a compatible Ray installation use python lake/run.py lake/example.csv --ray. Run lake/sedona_job.py under Spark with compatible Sedona Python and JVM artifacts to rank every hub by distance. Use a spatial index instead of the sample cross join for large networks. Load lake/stream.sql in Flink SQL with its Kafka connector for hourly distinct activity counts. Configure checkpoints, schema evolution, catalog and storage credentials independently. The offline geography job and streaming activity counts are separate examples. No automatic production lake replication is configured.

## Technical references

- https://mojaloop.io/ and https://github.com/mojaloop
- https://docs.mojaloop.io/technical/technical/transfer-journey/discovery.html
- https://tigerbeetle.com/ and https://github.com/tigerbeetle/tigerbeetle
- https://docs.tigerbeetle.com/coding/api-changes/
