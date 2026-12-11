# Station Health Service: Architecture & Design

## 1. Goal and scope

EV charging stations periodically send a health report: connectivity, latency, error count and firmware version. The service:

- validates each report and stores it
- computes a *network hygiene score* for it
- exposes APIs to see the latest status of a station, list the stations with poor hygiene, and read aggregated metrics

The brief asks not to over-engineer, so the implementation is a single, cleanly layered Django service. This document covers that service and how it would evolve to 100K+ stations on AWS.

## 2. High-level architecture

```
 Stations ──HTTP POST──▶  Django REST API  ──▶  PostgreSQL
                           │  views       (HTTP, OpenAPI)
                           │  serializers (validation, response shapes)
                           │  services    (write path: scoring, ingestion)
                           │  selectors   (read path: queries)
 Operators ◀── dashboard (/) ◀──GET──┘
```

- **Synchronous ingestion.** A report is validated, scored and written in one database transaction, and the response includes the score. At this scale that's simplest and easy to reason about. Section 5 shows where a queue goes when that stops being enough.
- **Services and selectors.** Business rules live outside the views. `services.py` owns writes and the scoring rules. `selectors.py` owns read queries. Views only translate HTTP. As a result:
  - the scoring rules are unit tested without HTTP or a database
  - moving ingestion to a queue worker later means calling `create_health_report()` from a different entry point
- **Score on write, not on read.** The score is computed once per report and stored. Reads such as "unhealthy stations" then become plain indexed queries, and each stored score stays reproducible even if the formula later changes. The trade-off is that changing the formula doesn't re-score history. A `score_version` column plus a backfill job would handle that if it ever matters.
- **Configuration from the environment.** The secret key, debug flag, database and threshold all come from env vars (12-factor), so one image runs locally, in CI and on AWS.

## 3. Data model

```
Station                              HealthReport
───────────────────────────────      ─────────────────────────────────────────
id              bigint PK            id                   bigint PK
station_id      varchar UNIQUE  1──* station_id           FK → Station
region          varchar NULL, idx    timestamp            timestamptz   (measured at)
created_at      timestamptz          connectivity_status  'online'|'offline'
-- current state (from newest report) latency_ms           float  CHECK >= 0
latest_report   FK → HealthReport    error_count          int    CHECK >= 0
latest_report_at timestamptz         firmware_version     varchar
latest_score    float, idx           hygiene_score        float  CHECK 0..100
latest_connectivity_status  idx      created_at           timestamptz   (received at)

UNIQUE (station_id, timestamp)  → idempotent ingestion; also the index for
                                  "reports of a station, newest first"
Index  (timestamp)              → time-range queries / retention
```

Key decisions:

- **Station vs. report.** Station identity and metadata (region) live separately from the append-only time series of reports.
- **Current state stored on the station.** On ingest, one conditional `UPDATE ... WHERE latest_report_at IS NULL OR latest_report_at < new.timestamp` copies the new report's score, status and time onto the station. It only moves forward in time, so it is safe under concurrent ingestion and ignores late, older reports. "Latest health" and "unhealthy stations" read these indexed columns, so their cost depends on the number of stations, not the size of the history. This costs one extra row update per report, a good trade for a read path operators hit all day.
- **Idempotent ingestion.** Stations retry and queues redeliver, so a unique constraint on `(station, timestamp)` plus a check in the service turns a repeat into a no-op: `200` with `duplicate: true` and the stored report (first write wins). A savepoint handles the race between two concurrent copies. Stations are created automatically by their first report (`get_or_create`), so no separate registration step is needed.
- **Integrity in the database, not just in Python.** Check constraints on latency, error count and score, the `online`/`offline` choices and the unique `station_id` hold even if some future code path skips the serializer.
- **"Latest" means newest `timestamp`, not newest arrival.** Stations on flaky links send reports late. Ordering by `(timestamp DESC, id DESC)` means a late, older report never hides a newer one. A test covers this.
- **`region` is optional.** The given payload has no region, but the brief asks for per-region metrics. I added an optional `region` field to the report, kept on the station. Stations without one appear under a `null` region. In production, region would come from a station registry rather than from the device.

## 4. API design

| Method & path | Purpose | Notes |
|---|---|---|
| `POST /api/health-reports/` | Ingest a report | `201` new, `200` + `duplicate: true` for a retry. `400` with per-field errors (including timestamps over 5 minutes in the future, which would otherwise hide real reports). |
| `GET /api/stations/{id}/health/` | Latest status | Includes `is_poor_hygiene`. `404` for an unknown station. |
| `GET /api/stations/unhealthy/?threshold=&limit=&offset=` | Stations with poor hygiene | Flagged if the latest report is offline or below the threshold. Sorted worst first. Paginated (default 50, max 500). |
| `GET /healthz`, `GET /readyz` | Liveness / readiness | Liveness never touches the database, so a database outage doesn't restart healthy containers. Readiness returns `503` when the database is down. |
| `GET /api/metrics/` | Total reports, average latency overall and per region | |
| `GET /api/schema/`, `/api/docs/`, `/api/redoc/` | OpenAPI 3 spec, Swagger UI, ReDoc | Generated from code |
| `GET /` | Dashboard | Static HTML/JS that uses only the JSON APIs above. It is a client of the API, not a second backend. |

The design choices:

- resources are nouns
- responses are explicit JSON with no bare lists, so fields such as `count` and `threshold` can be added without breaking clients
- every response is annotated so the OpenAPI spec stays accurate

**Scoring.** The score is a weighted sum: connectivity 40%, latency 30%, errors 30%. Latency and errors map through step functions to 0–100. A step function is easy to explain to NOC operators ("over 500 ms costs you"), and each boundary is unit tested.

**Offline is always flagged.** A station counts as having poor hygiene if its latest report is offline *or* its score is below the threshold. The score alone isn't enough: an offline station that reports perfect latency and zero errors scores exactly 60, which is not *below* the default threshold. For a NOC, an offline charger is the most important thing to surface, so it is flagged whatever the score.

**What I'd add next:**
- cursor-based pagination, if offset paging over a constantly changing list becomes a problem
- time-window filters on metrics
- `POST /api/health-reports/batch` for stations or gateways that buffer reports
- a URL version prefix (`/api/v1/`)

## 5. Scaling to 100K+ stations

The load: 100K stations reporting once a minute is about 1,700 writes per second, or roughly 144M rows a day.

1. **Separate ingestion from processing.** The API validates the report, puts it on a queue (SQS or Kinesis) and returns `202`. A pool of workers consumes the queue in batches, scores the reports and bulk-inserts them. This absorbs bursts, such as many stations reconnecting after an outage, and lets the API and the workers scale independently.
2. **Current state per station (implemented).** The station row already holds its latest score, status and time, updated by a forward-only conditional update (§3). "Unhealthy stations" therefore reads about 100K indexed rows, not a subquery over billions of reports. At higher write rates, this state could move to its own narrow `station_status` table to reduce row contention.
3. **Partition the time series.** Partition `health_report` by time, daily or weekly (native Postgres partitioning or TimescaleDB). Retention becomes "drop the old partition", so no expensive `DELETE`s. Old partitions are archived to S3 as Parquet, for Athena or for training the anomaly-detection models.
4. **Pre-aggregate metrics.** Workers maintain per-region, per-minute rollups, or a materialized view refreshed every minute. `/metrics` reads the rollups instead of scanning the raw table.
5. **Scale reads.** Send reads to Aurora read replicas and cache hot endpoints in Redis or ElastiCache for a few seconds. The API stays stateless, so it scales out horizontally behind a load balancer.
6. **Idempotency (implemented).** Queues deliver at least once. The unique `(station, timestamp)` constraint already makes redelivered messages harmless; batch workers would use `INSERT ... ON CONFLICT DO NOTHING`.

## 6. Extensions

None of this is built yet. It is how I would extend the service.

**Proactive alerting: tell people when something goes wrong.**
- **Alert when a station's state changes, not on every bad report.** Send an alert when a station goes from healthy to unhealthy, so people aren't flooded with repeats.
- **Alert on silence too.** If a station stops sending reports, something is probably wrong, so raise an alert after a few missed reports.
- **Send alerts where people will see them:** Slack, the on-call pager (PagerDuty) or a support ticket. On AWS, the alert would be passed along through EventBridge or SNS.
- **Avoid alert spam.** Wait for a problem to last, for example two bad reports in a row or five minutes of trouble, before alerting. Don't send the same alert for the same station twice.
- **Watch whole regions too.** If many stations in one region go offline together (say 15% of `us-west`), it is likely a wider outage, such as a network provider problem. Send one clear alert for the region instead of hundreds for single stations.

**Anomaly detection: spot unusual behavior early.** Start with simple rules that are easy to explain:
- **Compare each station with its own normal.** If a station usually has 50 ms latency and suddenly has 300 ms, flag it, even if its score still passes.
- **Compare groups of stations.** Group them by region, firmware version or hardware model. If, for example, every station on firmware 2.1.0 suddenly has twice as many errors, the new firmware is the likely cause.

These checks would run continuously on incoming reports (on AWS: Kinesis with Lambda) and feed into the same alerting described above. Machine learning comes later, only if the simple rules stop being good enough.

**Multi-region redundancy: keep running if one AWS region fails.**
- **Run the service in two or more AWS regions.** Each station sends its reports to the nearest region that is working (Route 53 routes the traffic).
- **One main database, with copies in the other regions.** If the main one fails, a copy takes over in under a minute (Aurora Global Database).
- **Hold incoming reports in a queue in each region (SQS).** If the database is briefly down, reports wait in line instead of being lost.
- **Keep it simple.** Letting every region write to its own database is much more complex and isn't needed for this workload. One main database with fast switch-over is enough.

## 7. Security

- **Station authentication.** Stations should authenticate with mutual TLS using per-device certificates (AWS IoT Core / ACM Private CA), or with per-station API keys checked at API Gateway. The authenticated identity must match `station_id` in the body, so one station can't send reports for another. *Not implemented here:* the API is deliberately open, and authentication is set explicitly to "none" so the gap is visible rather than accidental.
- **Operator access.** Use OIDC/SSO (for example Cognito federated with the corporate identity provider) with role-based access: read-only NOC roles vs. admin.
- **Input.** All input is validated in serializers and again with database constraints. The ORM prevents SQL injection. *Not implemented here:* in production, request-size limits and rate limiting per station and per IP (WAF / API Gateway throttling) would protect against misbehaving firmware.
- **Secrets and transport.** Secrets come from the environment, from Secrets Manager in AWS. Nothing is committed: `.env` is git-ignored and `.env.example` ships instead. TLS everywhere, the database is encrypted at rest (KMS), and the database sits in private subnets.
- **Container.** The container runs as a non-root user from a slim base image. *Not implemented yet:* dependency and image scanning (pip-audit, ECR scanning or Trivy) would run in CI alongside the tests (see §9).

## 8. Testing strategy

| Layer | What | Where |
|---|---|---|
| Unit | Every scoring boundary, weights, threshold logic, settings override. Fast, no database. | `stations/tests/test_scoring.py` |
| Integration | Full HTTP → service → PostgreSQL paths: ingestion, validation errors for each field, missing fields, future timestamps, duplicates and retries, late/out-of-order reports, stored current state, 404s, recovered vs. unhealthy stations, thresholds, pagination, metrics, OpenAPI and doc pages | `stations/tests/test_api.py` |
| Ops | Liveness, readiness (including a simulated database outage), dashboard, demo-data command | `test_health.py`, `test_dashboard.py` |

There are 83 tests. They run against real PostgreSQL, not SQLite, so constraints and ordering behave exactly as in production.

**Next layers:**
- contract tests that diff the generated OpenAPI spec in CI
- a k6 or Locust load test on ingestion before each scaling change
- property-based tests (Hypothesis) to check the score always stays within 0–100

## 9. CI/CD

1. **On every pull request.** This step is implemented in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml):
   - lint and format (ruff)
   - `makemigrations --check`, so no missing migrations
   - `pytest` against a PostgreSQL 17 service container
   - `manage.py spectacular --validate --fail-on-warn`
   - build the Docker image and smoke-test the Compose stack via `/readyz`
   - to add next: coverage reporting and image scanning (Trivy)
2. **On merge to main:**
   - build and push the image to ECR, tagged with the git SHA
   - deploy to staging (ECS Fargate) with migrations as a one-off task *before* the new version takes traffic
   - smoke tests against staging
3. **Production:** manual approval, then an ECS rolling or blue/green deploy (CodeDeploy). Automatic rollback triggers on failed health checks or a rising error rate in CloudWatch. Migrations must stay backward-compatible ("expand, then contract") so old and new versions can run side by side during the rollout.
4. **Infrastructure:** defined as code (Terraform or CDK) in the same pipeline.

## 10. AWS mapping

| Concern | Local / this repo | AWS |
|---|---|---|
| Edge, auth, throttling | — | API Gateway (or ALB + WAF); IoT Core for mTLS device auth |
| API service | gunicorn container | ECS Fargate service, autoscaled on CPU / request count |
| Ingestion buffer | (synchronous) | SQS (or Kinesis Data Streams for ordered, replayable streams) |
| Scoring workers | `services.create_health_report` | ECS worker service or Lambda consuming SQS in batches |
| Database | PostgreSQL 17 | Aurora PostgreSQL (Global Database for multi-region), RDS Proxy |
| Cache | — | ElastiCache (Redis) |
| Alerting | — | EventBridge → SNS → PagerDuty / Slack |
| Archive & analytics | — | S3 (Parquet) + Athena; SageMaker for heavier anomaly models |
| Secrets & config | `.env` | Secrets Manager / SSM Parameter Store |
| Observability | gunicorn access logs | CloudWatch logs, metrics and alarms; X-Ray / OpenTelemetry traces |

## 11. AI-assisted development

Full details are in [AI_USAGE.md](AI_USAGE.md). In summary:

**Validating AI-generated code.** Nothing was accepted just because it looked plausible. Every AI change was:
- run through the test suite against real PostgreSQL
- checked with `makemigrations --check` and OpenAPI schema validation
- exercised by hand against the running container (curl and the doc UIs)

Each scoring weight and threshold was checked by hand-calculating the expected scores, which caught a real gap: an offline station with otherwise perfect metrics scored exactly 60 and wasn't flagged. It is now flagged explicitly (see §4).

**How AI influenced the architecture.** AI was most useful as a fast sounding board and checklist for the "what would 100K stations need" discussion. Ideas such as the current-state table, idempotent upserts and partitioning are standard patterns that AI surfaced quickly. The decisions about what to *leave out* of the implementation, to stay inside the brief's "don't over-engineer", were mine.

**Trade-offs.** AI is very fast for boilerplate: Docker files, serializers, parameterised test tables and documentation structure. It is weaker at knowing *this* environment. For example, the blank ReDoc page came from an unpinned CDN dependency (`redoc@latest`) that changed under the project. Finding that needed the browser console, not code generation. The risk with AI is volume: it is easy to accept more code than you understand. Keeping the design small and reviewing every diff was the countermeasure.
