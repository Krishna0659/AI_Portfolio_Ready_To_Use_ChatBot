# Decisions and limits

## Why PostgreSQL?

The same transaction can lock an import, reject an expired token and append evidence. Adding a second queue would require another delivery boundary. SKIP LOCKED protects individual jobs. A transaction-scoped advisory lock additionally serializes the tenant count and claim under READ COMMITTED. A busy tenant is skipped, never waited on. A hash collision can delay an unrelated tenant by one pass. This gives visiting fairness, without a hard latency guarantee. A slow crawl can still delay the next pass. The queue cap serializes inserts on a configuration row and scans a partial index. Benchmark that row before raising the limit. Do not move these transactions to repeatable read without revisiting admission.

## Why keep one writer?

[Chroma system constraints](https://cookbook.chromadb.dev/core/system_constraints/) rule out concurrent writer processes sharing a local persistence directory. deploy/compose.yml uses one HTTP server with a data volume. The knowledge service owns a separate state file and a process-local lock. Even separate HTTP clients cannot make the state file atomic across replicas. Keep one Uvicorn worker. HTTP access is not high availability.

A digest covers the full approved request. Matching staged IDs belong to the tenant, profile and digest. A failed acknowledgement can be retried without repeating completed batches. ID checks assume trusted storage and do not detect vector corruption. Changed generations still rebuild. Preserving provenance precludes merging equal passages from different sources. Only identical embedding inputs in a batch share work. Existing superseded snapshot cleanup and generation tombstones stay in place.

## Why no shared cache or storage migration?

The benchmark does not measure repeated real embedding cost. A shared cache would need permission identity, tenant, generation, snapshot digest, model revision, preprocessing policy and reliable invalidation on revocation. Local object paths work on one VM with a shared volume. A multi-host rollout needs an isolated adapter test for put, read, checksum, concurrent deletion and erasure replay. No provider migration is justified by these measurements.
