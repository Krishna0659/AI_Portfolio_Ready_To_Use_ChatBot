# Disaster recovery

## Isolated PostgreSQL drill

scripts/scale_queue.py used a disposable PostgreSQL 16 cluster, removed one synthetic source and dumped a quiescent database. It created a new database from template0 in that same isolated cluster and ran pg_restore with exit-on-error. It verified 499 surviving snapshots and absence of the deleted tenant's source. [Evidence](evidence/queue.json)

| Observation | Value |
|---|---:|
| PostgreSQL custom dump size | 208,095 bytes |
| Dump duration | 1.276 s |
| Create empty database and restore | 4.941 s |

The deletion preceded the dump. This proves neither post-backup deletion replay nor full account erasure. The test had no concurrent writes or serving traffic. RPO, application RTO, encryption round trip, vector recovery, citations and service interruption remain unmeasured. No hosted service was interrupted.

## Full drill still required

1. In a disposable isolated VM, generate synthetic objects, approve a known version, index it and record query citations. Delete one source. Record a UTC write watermark and health probes.
2. Keep the quiescence protocol in deploy/backup.sh. It archives PostgreSQL, object, knowledge and Chroma volumes together with environment files. The existing script hardcodes production paths. Never run it against staging without remapping every path, volume and upload destination. Use an isolated key and disabled external upload.
3. Record first failed probe, backup bytes, completion and first healthy answer. AES-CBC encryption alone does not authenticate the archive. Verify an independently protected signature before decrypting. Restrict and clean plaintext staging even on failure.
4. After the backup, erase a second source and an account. Preserve deletion records independently. Restore to an empty offline VM with fresh volumes, network isolation and provider calls disabled. Drain or invalidate outstanding leases and replay later deletions using the existing deletion workflow before enabling any reads. Block reopening if the deletion history is unavailable.
5. Compare authorized snapshot hashes and source checksums, check a known citation, an unanswerable query and cross-tenant denial. Verify both erased scopes and stale generations remain unavailable. Measure recovery through the first correct answer and data loss against the write watermark. A daily timer alone cannot establish RPO.
6. Keep writes paused during backup until a tested versioned object scheme and retained approved content permit deterministic reconstruction. kb_sync clears content on successful delivery. Rebuilding from a queue payload alone would lose data.
