# Failure and replay

| Fault | Expected boundary | Evidence for this change |
|---|---|---|
| Client loses a Chroma acknowledgement | Retry the identical snapshot, read existing IDs, write gaps and verify every batch | test_staging simulates a disconnect after 64 writes and a missing readback |
| Importer dies | A 60-second lease expires, then claim recovers or exhausts five attempts | Existing tests/worker-crash.test.ts, process kill still pending |
| Late delivery | Reject expired token or mismatched generation in worker_finish_kb | SQL review only |
| Concurrent cancellation | Existing cancel/detach route clears the token, late results cannot commit | Re-run tests/worker-role.test.ts before promotion |
| Membership or approved source changes during chat | Recheck membership, draft, event, generation and token before returning | packages/domain/rag.ts chat, race test pending |
| Model 429, timeout, unavailable service | Preserve existing deadlines and failure handling, never substitute an unsupported generated answer | services/rag/gemini.py and services/rag/load_check.py, integrated outage drill pending |
| Full queue | Reject insert with P4290, API returns 429 with retry delay | Concurrent saturation drill pending |
| Pool exhaustion | Connection timer, database readiness failure | Pool saturation drill pending |

Run `python -m unittest test_staging` from services/knowledge-base. On staging stop one worker during parsing, restart after lease expiry, then repeat while a batch is pending. Observe a single active generation, no duplicate evidence and monotone purge state. Disconnect Chroma, then restore it and verify the pending outbox drains. Do not clear pending rows manually. Purge retries remain durable, with a capped jittered delay, because permanently abandoning erasure is unsafe.

Keep invalid input (400/422), authorization failures (401/403), changed generation (409), insufficient evidence, dependency errors (503) and timeout (504) distinct in tests. The bridge still collapses some dependency exceptions into generic API errors. End-to-end mapping is incomplete.
