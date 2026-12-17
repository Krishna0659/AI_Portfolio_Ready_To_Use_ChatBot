# SiteSage scalability report

Baseline commit 33a43cd3d4cf1687d9b083621238278774786373. References below use pre-change files.

| Area | Finding |
|---|---|
| API | app/api/v1/[...path]/route.ts:38–50,81–82 handles uploads, intake limits, duplicate locators, sync and cancellation. packages/domain/authorization.ts:4–8 sets transaction identity and checks active membership. |
| Data | packages/db/schema.sql:20–27 defines jobs, one open job per source, evidence and immutable versions. scripts/setup.ts grants runtime access then restricts it. packages/db/tenancy.sql enforces workspace membership. |
| Load | packages/db/index.ts:10–14 hardcodes three pool limits. apps/worker/index.ts:14–19,51–56 waits for cleanup and delivery, then visits every tenant serially. docs/WORKER_RECOVERY.md describes 15 s renewals and 60 s expiry. |
| Concurrency | packages/db/worker.sql:4–34 uses SKIP LOCKED, attempts and lease tokens. Separate jobs of one tenant could run on different processes. packages/domain/jobs.ts:7–24 handles retry classification and cooldowns. |
| Publication | packages/db/rag.sql:24–34,59–74 requires consent, prioritizes purges and fences receipts by generation and token. Expired receipts could still be accepted. packages/domain/rag.ts:31–43 bridges delivery, then chat rechecks access before return. |
| Search | services/knowledge-base/app.py:315–357,359–436,504 onward serializes state, replaces interrupted stages and processes the full batch. Query filters by tenant/profile/snapshot and scans a bounded lexical corpus. ranking.py and parent_retrieval.py fuse and rerank. quotas.py caps aggregate facts per tenant. |
| Deployment | deploy/compose.yml:20–63 pins Chroma 1.4.1 and shares object storage. deploy/Caddyfile has one upstream. app/api/health/route.ts:9–22 checks the database only. |
| Recovery | deploy/backup.sh:9–24 stops all writers and archives data and credentials. docs/CLOUD_HOSTING.md:28–33 describes nightly Azure retention. docs/RAG_LOAD_DRILL.json reported 128 overload rejections in 131 synthetic requests, with provider concurrency two. That earlier drill excludes live capacity. |

## Method

Windows, 16 logical CPUs, 25,463,480,320 bytes host RAM. No hard CPU or memory reservation. Background activity and concurrent test setup introduce noise. Python 3.13, numpy 2.2.6, psutil 5.9.5, FastAPI 0.129.0, psycopg2 2.9.11. PostgreSQL 16.11 client tools on PATH, distinct from staging PostgreSQL 17. Run in a clean test checkout without production secrets. Do not run Python with optimization because the drill uses assertions.

```sh
git show 33a43cd3d4cf1687d9b083621238278774786373:packages/db/worker.sql > baseline.sql
python scripts/scale_queue.py --compare-local-baseline
```

The harness creates a disposable loopback cluster. It tests actual SQL functions with 1/2/4 concurrent worker-role connections, rotating passes and a 5 ms extraction double. Both arms share the new admission trigger and indexes. The before arm restores the previous function bodies. This is a comparison of claim and completion functions, not full application versions. Queue age includes fixture creation. Every completion is immediately replayed and must fail. No standby or live database is contacted.

## In-memory partition sweep

[Raw corpus results](evidence/corpus.json) · [Ablation](RETRIEVAL_EVALUATION.md)

| Tenants | Total rows | Threads | Requests/s | p50 ms | p95 ms | p99 ms |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1000 | 10 | 457.4 | 2.008 | 75.636 | 143.905 |
| 10 | 1000 | 25 | 473.2 | 1.889 | 23.433 | 39.839 |
| 10 | 1000 | 50 | 488.9 | 1.837 | 9.283 | 18.378 |
| 10 | 1000 | 100 | 471.6 | 1.876 | 13.823 | 42.849 |
| 100 | 10000 | 10 | 483.4 | 1.949 | 59.609 | 111.916 |
| 100 | 10000 | 25 | 458.8 | 1.937 | 12.473 | 48.28 |
| 100 | 10000 | 50 | 339.6 | 2.007 | 9.175 | 36.555 |
| 100 | 10000 | 100 | 310.9 | 2.018 | 8.721 | 67.526 |
| 500 | 100000 | 10 | 212.9 | 5.674 | 171.217 | 272.199 |
| 500 | 100000 | 25 | 152.6 | 7.037 | 511.4 | 871.971 |
| 500 | 100000 | 50 | 143.7 | 6.299 | 111.449 | 249.862 |
| 500 | 100000 | 100 | 154.4 | 5.889 | 116.57 | 293.541 |

Synthetic vectors are partitioned first, then searched with NumPy, BM25 and fusion. This is 100–200 rows per tenant. A single query template, short bursts, executor thread ceilings and no network limit generalization. Timings exclude executor wait. A foreign prefix fails the run. All bursts completed. No sustained SLO or saturation limit was established. These are separate experiments from the ablation, which searches 1,000 rows per query.

The docker engine was unavailable. No measured production ingestion latency, actual parser throughput, model embedding throughput, Chroma write or query latency, pool utilization under HTTP load, real citations, sustained error rate or maximum workload. No Gemini calls, first-token or full-answer measurements. The current bridge buffers responses. A capped live test needs explicit provider budget and separate first-byte versus first-generated-token instrumentation.

## PostgreSQL results

[Raw SQL drill](evidence/queue.json). Single pass per configuration.

| Tenants | Worker connections | Before jobs/s | After jobs/s | After p95 claim age (ms) |
|---:|---:|---:|---:|---:|
| 10 | 1 | 56.56 | 54.11 | 1872.8 |
| 10 | 2 | 79.74 | 83.37 | 1247.57 |
| 10 | 4 | 90.49 | 93.29 | 1113.14 |
| 100 | 4 | 63.54 | 63.78 | 1370.3 |
| 500 | 4 | 64.73 | 64.32 | 5331.99 |

Across both arms 1,800 evidence completions succeeded and 1,800 immediate duplicate attempts returned false. This verifies SQL evidence fencing only. Simultaneous active publication under real Chroma faults remains a release gate.

At ten tenants the new functions delivered 1.54× and 1.72× one-worker throughput at two and four workers (77% and 43% parallel efficiency). Four workers gained 3.1% over four baseline workers. One worker was slower, and at 500 tenants four workers were slightly slower. These small changes may be noise. The main benefit is tenant admission control. Profile the per-tenant scan and empty claims before increasing replicas.

## Verification status

`python services/knowledge-base/offline_tests.py` passed 42 tests in 14.106 s using the repository's Chroma and model doubles plus a whitespace tokenizer. This includes authorization, credential revocation, fault injection and resume behavior. Unmodified discovery did not pass locally. The container tokenizer was unavailable and several HTTP assertions returned 503. Run the model-backed suite in staging. Node 24 parsed all six changed TypeScript files. Type checking, a full Next build, full role migrations and the staging overlay remain unverified. No production rollout.
