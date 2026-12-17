# Isolated staging on a single host

Use a fresh Docker engine with Compose 2.24.4+ and synthetic credentials. Create deploy/stage.database.env, stage.application.env and stage.knowledge.env using the formats in CLOUD_HOSTING.md. Use only internal database and knowledge DNS names. Set APP_ORIGIN=http://localhost:8181. Do not copy production files. Leave provider keys unset. Set a random OPS_TOKEN and separate KB_PROBE_KEY (at least 32 characters each). Only the probe key is shared with knowledge. Configure RAG_KB_URL=http://knowledge:8080.

```sh
stage() { docker compose -p sitesage-stage -f deploy/compose.yml -f deploy/compose.staging.yml "$@"; }
stage config --quiet
stage build web knowledge
stage up -d database
# Use stage-only admin credentials for setup. Supply the role URLs required by scripts/setup.ts.
stage run --rm --no-deps -v "$PWD/deploy/stage.migration.env:/app/.env.local:ro" web node node_modules/tsx/dist/cli.mjs scripts/setup.ts
stage up -d --scale web=2 --scale worker=2
```

The overlay is unverified. Use a read-only migration file readable by the container's node user. Verify loopback binding, DNS balancing, identical image and auth configuration on both replicas, graceful drain and replica failover before traffic. The stage overlay disables generation and caps CPU per container. Memory limits come from compose.yml. Stay on Azure. The object volume, Chroma server, knowledge process, proxy, database and VM are single points of failure. A second host needs a tested shared storage adapter and deletion consistency. No blob adapter was validated.

GET /api/health/live reports process liveness. Existing /api/health tests PostgreSQL readiness. GET /api/health/ops takes Authorization Bearer with OPS_TOKEN. Limit to private monitoring. The probe uses knowledge /health/probe and Chroma count together. Pool counts describe that web process only. Worker count reflects pulses during the last minute, not forward progress. Publication lag starts at the pending event. Completions count retained import snapshots including partial results. Watch oldest queue age alongside successful completions. Missing metrics must not be interpreted as zero.

Budget connections by summing each replica's active pool maxima plus administration and restore headroom. PG_WEB_MAX, PG_IDENTITY_MAX and PG_WORKER_MAX default to 8, 4 and 4. PG_CONNECT_MS, PG_STATEMENT_MS and PG_IDLE_TX_MS default to 5000, 30000 and 60000. Start WORKER_CONCURRENCY at 1, raise to 2 then 4 only while heartbeat headroom holds. Database owner controls import_limits. Stage-only rollback means drain workers, revert images and remove the limit_imports trigger, then reapply the baseline worker and RAG functions with the migration owner. Rehearse with a fresh dump first. No production migration is authorized.
