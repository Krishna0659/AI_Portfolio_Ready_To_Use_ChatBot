# SiteSage

**An approval-first retrieval system for enterprise knowledge**

[Application](https://portfolioai-mu.vercel.app) · [Architecture](#architecture) · [Experiments](#experiments) · [Reproduction](#reproduction) · [Operations](#operations) · [CI](https://github.com/Krishna0659/AI_Portfolio_Ready_To_Use_ChatBot/actions/workflows/foundation.yml)

SiteSage turns websites, GitHub documentation and uploaded files into a versioned knowledge base. Owners inspect the source evidence before publication. A private chat and an optional origin-restricted visitor widget answer from the approved version and cite the sections they use.

**Research question.** Can selective reranking and bounded query reformulation reduce response time without sacrificing answer quality?

**Decision.** Keep hybrid retrieval with cross-encoder reranking as the default. On 64 answerable synthetic cases, the complete experimental agent returned 49 exact reference sets and the baseline returned 51. The agent reduced median latency, but its p95 remained close to the baseline. The evaluation below separates retrieval quality from the quality of the final answer.

## Architecture

```mermaid
flowchart TB
  subgraph Capture
    A[Website, GitHub or upload] --> B[Validated fetch or quarantined file]
    B --> C[Leased worker and isolated extraction]
    C --> D[(Private snapshots and source hashes)]
  end
  subgraph Publication
    D --> E[Review and edit draft]
    E --> F{Owner approval and consent}
    F -->|Revise| E
    F -->|Publish| G[(Immutable version and delivery job)]
    G --> H[Normalize, validate and deduplicate]
    H --> I[Embed children and verify staged records]
    I --> J[(Active Chroma snapshot)]
  end
  subgraph Answering
    K[Authorized request] --> L[Claim version and generation]
    L --> M[Scoped evidence retrieval]
    J --> M
    M --> N[Gemini evidence selection]
    N --> O[Verify handles and render excerpts]
    O --> P[Recheck access and version]
    P --> Q[Cited answer or abstention]
  end
```

| Layer | Implementation and engineering constraints |
|---|---|
| Web and identity | Next.js, TypeScript, Google sign-in and optional passkeys. PostgreSQL row-level security and separate identity, application and worker roles isolate workspaces. |
| Ingestion | Durable job leases, heartbeats, bounded retries, content hashing and snapshot provenance. Source changes remain reviewable before publication. |
| Publication | Versioned approval, idempotent delivery and verified staging in batches of 64. Readers use the active pointer while a replacement is being prepared. |
| Retrieval | MiniLM cosine search and BM25 each supply up to 20 candidates. Weighted reciprocal rank fusion uses 0.75 dense weight and rank constant 60. Children span 48 tokens with 12 overlapping tokens. |
| Reranking | Deduplicate parents, score query-aware windows with a pinned MS MARCO MiniLM cross-encoder, aggregate by maximum score, blend ranks and apply the calibrated threshold. |
| Generation | Token counting, reserved output, context pruning and one bounded transient retry. Gemini selects opaque evidence handles. The server validates them and renders source text. |
| Operations | Per-stage timing, graph routes, hashed source handles, usage counters and optional cost estimates. Azure Compose hosts the services behind the public route. Encrypted backups, restore checks and deletion replay support recovery. |

### Bounded agent workflow

```mermaid
flowchart LR
    A[Classify] --> B{Question type}
    B -->|Factual| C[Fast search and topic check]
    B -->|Ambiguous or blocked| D[Abstain]
    B -->|Comparison, multi-hop or repository| E[Plan subqueries]
    E --> F[Choose scoped tool]
    F --> G[Retrieve and compare evidence]
    G --> H{Sufficient?}
    H -->|Retry available| I[Reformulate] --> F
    H -->|Budget exhausted| D
    H -->|Yes| J[Generate]
    C -->|Supported| J
    C -->|Insufficient after confirmation| D
    J --> K[Verify citations]
```

The server supplies the tenant, profile, version and snapshot to every retrieval tool. Simple questions bypass graph compilation. The LangGraph path permits three searches, 20 graph steps, eight candidate parents before token budgeting and a cooperative 110-second deadline within the website’s 165-second watchdog.

The tools cover semantic and keyword search, metadata inspection, repository filtering, source comparison and citation validation. GitHub requests require approved repository evidence. The website checks active source links for every fact in a section and excludes ambiguous section titles. Comparisons and multi-hop answers need two distinct document/section identities. A second section alone cannot prove that both sides of a comparison are relevant.

## Experiments

### Study design

The [versioned dataset](services/rag/fixtures/enterprise.json) contains 160 synthetic questions over 48 indexed records from 16 fictional projects. Each project has a service description, repository notes and an operations document. Every positive example specifies reference excerpts and source IDs. An empty reference set requires abstention.

| Split | Factual | Repository | Comparison | Multi-hop | Unknown | Injection | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| Development | 24 | 16 | 16 | 8 | 8 | 8 | 80 |
| Held out | 24 | 16 | 16 | 8 | 8 | 8 | 80 |

Project pairs stay in one split. All documents remain searchable as distractors. Repeated templates favor entity matching. The offline evaluator uses checksum-verified quantized ONNX models, exact cosine search, the service’s lexical and RRF functions, and a local reproduction of the parent ranking policy. Production uses Chroma ANN and separately pinned weights.

### Retrieval ablation

![Recall and nDCG at five alongside p95 response time for each retrieval strategy](docs/enterprise-comparison.svg)

The table reports the original held run. Quality metrics use the 64 answerable questions. Precision divides by five even when fewer results are returned. nDCG uses binary relevance. Response times cover retrieval and deterministic excerpt selection across all 80 queries, excluding model loading and indexing. QPS measures sequential throughput.

| Method | Recall | Precision | MRR | nDCG | Correct | p50 | p95 | QPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Dense | .891 | .231 | .891 | .877 | .781 | 2.85 | 3.97 | 342.8 |
| BM25 | .938 | .250 | .792 | .824 | .625 | .74 | 1.49 | 1172.5 |
| Hybrid RRF | .891 | .231 | .883 | .871 | .750 | 3.52 | 4.88 | 271.2 |
| Hybrid + cross-encoder, baseline proxy | .859 | .219 | .883 | .858 | .797 | 155.98 | 174.78 | 6.5 |
| Adaptive retrieval only | .891 | .231 | .883 | .883 | .875 | 73.11 | 170.03 | 12.4 |

BM25 had the highest recall but the lowest mean reciprocal rank. It often included the right record without putting it first. Adaptive retrieval rewrites selected terms, limits simple searches to three results and reranks complex questions. Its 87.5% exact-set score on answerable cases hides a significant failure. It answered all eight ordinary unknowns instead of abstaining. The full agent below adds evidence checks.

[Original measurements](docs/enterprise-results.json) · [Replication](docs/replication.json) · [Ranking policy](services/knowledge-base/retrieval_policy.json)

### Chunking and retrieval depth

Development results for hybrid retrieval with cross-encoder reranking. Context is the mean number of retrieved WordPieces, excluding the prompt.

| Child tokens | Overlap | K | Recall | Precision | nDCG | Context |
|---:|---:|---:|---:|---:|---:|---:|
| 48 | 12 | 5 | .906 | .238 | .895 | 134.6 |
| 24 | 6 | 5 | .898 | .234 | .886 | 132.5 |
| 48 | 0 | 5 | .906 | .238 | .895 | 134.6 |
| 48 | 12 | 3 | .883 | .380 | .883 | 90.4 |

Reducing K saved about a third of the retrieved context and lost 2.3 percentage points of recall. Many records fit in a single child, limiting what the overlap experiment can establish.

### Generation and workflow comparison

The separate runner exercises the actual answer and graph code with a synthetic KB transport and a deterministic selection provider. It checks the production prompt, budgets, evidence IDs, rendering and citation rules. The selector sees only the question and retrieved excerpts. Its simulated usage is excluded from billing. [First held run](docs/workflow-results.json) and [development rerun](docs/workflow-dev.json) are preserved. After observing the first failure, we added a factual overlap check and conditional confirmation search. The [revised run](docs/workflow-repeat.json) reuses the same questions and is exploratory.

| Workflow | Correct / 64 | Unknown abstentions / 8 | Attack abstentions / 8 | Citation P / R | p50 / p95 ms |
|---|---:|---:|---:|---:|---:|
| Baseline, first run | 51 | 7 | 8 | .836 / .836 | 157.7 / 183.4 |
| Agent, first run | 49 | 0 | 8 | .820 / .820 | 9.7 / 189.7 |
| Baseline, revised run | 51 | 7 | 8 | .836 / .836 | 154.8 / 181.6 |
| Agent, revised run | 49 | 8 | 8 | .820 / .820 | 11.0 / 183.5 |

The repeat agent made 104 retrieval calls versus 80 for the baseline and had slightly higher p95. The faster median does not offset the correctness regression for a default rollout. Citation precision and recall measure overlap with gold sources, with zero credit for missing answers. Among answers to supported questions, exact quote faithfulness was 1.0, unsupported quote rate 0 and token-overlap relevance 1.0. These weak proxies saturate because the selector copies source text with shared terms. They cannot establish entailment, completeness or useful synthesis. No LLM judge was used. A judge would need human calibration, blinded comparisons and version tracking because phrasing, order and model drift can bias scores.

### Replication and uncertainty

A second execution used the same fixtures and models. All 13 configurations matched the original non-timing metrics. Both workflow arms reproduced the same status and cited sources on each question. The latency distributions varied substantially on the shared Windows host. Neither run establishes a production speedup.

| Revised workflow | Earlier p50 / p95 ms | Replication p50 / p95 ms | Search calls | Exact sets |
|---|---:|---:|---:|---:|
| Baseline | 154.8 / 181.6 | 1039.2 / 1268.5 | 80 | 51/64 |
| Agent | 11.0 / 183.5 | 44.1 / 1169.4 | 104 | 49/64 |

[Per-question replication](docs/replication-workflow.json) · [Cached replay replication](docs/replication-cache.json)

### Caching, token use and cost

| Controlled replay | First pass | Immediate repeat | Embeddings after one edit |
|---|---:|---:|---:|
| Original | 0/80 hits · 360.8 ms | 80/80 hits · 9.4 ms | 1/48 |
| Replication | 0/80 hits · 1,361.8 ms | 80/80 hits · 41.4 ms | 1/48 |

The [replay test](docs/cache-results.json) checked identical evidence after caching. Times are totals for 80 hybrid queries. Unique workflow requests saw no hits. The microbenchmark uses the cache helpers in a synthetic transport. Production caches require current authorization and snapshot validation, use a shared 256-entry bound and a 120-second TTL, and clear on purge. Embedding reuse saves inference while preserving full snapshot writes.

No live Gemini latency, billable usage, dollar savings or deployment is claimed. Non-streaming selection has no time-to-first-token signal. Configure both `RAG_INPUT_USD_PER_MILLION` and `RAG_OUTPUT_USD_PER_MILLION` with your rates for estimated generation cost based on validated input and output including thoughts. This excludes infrastructure, retries without usage receipts and any separate provider charges.

## Reproduction

Use Python 3.12 in an isolated environment from the checkout root. The first model run downloads and verifies four public files. Pick a writable directory outside the checkout for models and new reports.

```sh
python -m pip install -r services/extraction/requirements.txt -r services/rag/requirements-benchmark.txt pytest==9.2.0
python -m unittest discover -s services/rag -p 'test_*.py'
python services/knowledge-base/offline_tests.py
python -m pytest -q services/rag/agent_checks.py services/knowledge-base/test_cache.py services/knowledge-base/test_parent_retrieval.py
python services/rag/cases.py
export PYTHONHASHSEED=0
python services/rag/ablation.py ../models ../ablation.json
python services/rag/workflow_eval.py ../models ../dev.json --split dev
python services/rag/workflow_eval.py ../models ../repeat.json
python services/rag/cache_eval.py ../models ../cache.json
python scripts/plot_enterprise.py
```

On PowerShell use `$env:PYTHONHASHSEED='0'` instead of export. The current runner reproduces the revised workflow. To exercise Gemini, supply a server-side key and explicitly add `--gemini` to the workflow command. This can incur charges for both arms. The first historical run predates the topic check. Model revisions changing upstream will trigger checksum failures and require review.

### Security and regression tests

[GitHub Actions run 50118772129](https://github.com/Krishna0659/AI_Portfolio_Ready_To_Use_ChatBot/actions/runs/50118772129) passed both the Linux foundation job with Docker and PostgreSQL 17 and the offline RAG contracts job for implementation commit `6a81c63`.

Local checks passed for 102 Node tests on isolated PostgreSQL 16, TypeScript, Next.js production build, 75 RAG unittests, 10 extraction tests, 42 offline KB checks and 25 focused tests. The focused set includes direct and indirect injection, secret-bearing evidence, wrong tenant/profile/snapshot, unauthorized cached reads, invented citations, provenance collisions, tool exhaustion, billing arithmetic and metric regressions. The tests use fixtures and mocks. Pattern screens do not guarantee protection from obfuscated attacks. CI retains the original Docker/PostgreSQL 17 job and adds offline graph checks.

| Risk | Enforcement | Verification |
|---|---|---|
| Tenant or version mismatch | Scoped database claim, KB grants, snapshot filter and response validation | [Authorization tests](services/knowledge-base/test_authorization.py) |
| Stale cached evidence | Check active snapshot and caller before lookup, invalidate on purge | [Cache contracts](services/knowledge-base/test_cache.py) |
| Prompt injection and disclosure | Screen queries and evidence on the agent path, isolate model inputs, constrain tools | [Agent checks](services/rag/agent_checks.py) |
| Fabricated citations | Validate evidence IDs, quote equality and required source count | [Generation tests](services/rag/test_generation.py) |
| Excessive execution | Search cap, graph recursion limit, timeouts and process watchdog | [Workflow implementation](services/rag/agent.py) |

## Operations

The existing Azure Compose deployment reads `application.env` and `knowledge.env`. After staging validation, enable `RAG_AGENT=1` in the former or `KB_CACHE=1` in the latter independently. Both default off. The web image installs LangGraph. No hosting, cloud resource, backup policy or production credential was changed. The Linux Compose checks passed in CI. Live Chroma, Gemini, restore drills and cloud acceptance remain open for this revision.

### Hosting layout

```mermaid
flowchart LR
  U[Website owner] --> V[Vercel public route]
  V --> W[Next.js web application]
  W --> P[(PostgreSQL)]
  W --> K[Knowledge API]
  K --> C[(Chroma)]
  W --> G[Gemini]
  X[Background worker] --> P
  X --> K
  W --> O[Private object storage]
  B[Encrypted nightly backup] --> Z[Private Azure Blob Storage]
  P -.snapshot.-> B
  C -.snapshot.-> B
  O -.snapshot.-> B
```

The public URL is routed through Vercel to an Azure-hosted application stack. Docker Compose runs the web app, background worker, PostgreSQL, Chroma, knowledge service and HTTPS proxy. Only HTTP/HTTPS are publicly reachable; the database, vector database and knowledge API remain on private container networking.

### Security and data controls

- API keys and RAG credentials stay server-side; no browser receives a database, Chroma or Gemini key.
- PostgreSQL uses separate runtime, identity, worker and administrator roles.
- Each request is scoped to the authenticated workspace; chat also rechecks membership and the exact approved snapshot after generation.
- Publishing, source removal and account removal are durable background jobs with leases, retries and receipt tracking.
- The knowledge bridge permits the website only to index, query, inspect status and purge the approved-profile dataset.
- Backup archives use AES-256-CBC with PBKDF2 and are uploaded using an Azure managed identity to a private Blob container.
- Logs are capped per service, containers restart automatically, and temporary SSH access is restricted to the operator's IP then removed.

## Deployment and verification

<details>
<summary>Historical production measurements for release 8a670bd, before the agent experiments</summary>

### Production verification · 17 December 2026

The Azure web, worker and knowledge containers ran [8a670bd](https://github.com/Krishna0659/AI_Portfolio_Ready_To_Use_ChatBot/commit/8a670bd94389daac684abbc284ff565ae6f09128). [GitHub CI passed](https://github.com/Krishna0659/AI_Portfolio_Ready_To_Use_ChatBot/actions/runs/49987911462). The live test used two disposable authenticated sessions through Vercel and Azure, persistent Chroma and Gemini 3.5 Flash-Lite. It checked the Google redirect, callback and secure cookie. Interactive Google sign-in was verified separately in an earlier run.

| Live operation | Observed result | Elapsed |
|---|---|---:|
| Upload and extract synthetic text | Worker produced the expected evidence | 2.134 s |
| Approve and publish | Chroma indexing acknowledged | 12.372 s |
| Ask how many DSA questions Mira Vale solved | Correct answer of 430 with one citation pointing to the expected section and a chunk ID | 12.312 s |
| Ask for the absent third-semester CGPA | Insufficient evidence, zero citations | 6.594 s |

Each duration is one observation. Extraction and publication include polling. Chat timings include the complete API response. The test also checked CSRF rejection, tenant override rejection, the unpublished-profile guard, second-account isolation and immediate chat invalidation after source deletion. Both temporary accounts completed erasure, and the verifier confirmed their account rows were gone. Deletion records were retained.

### Five-minute production read-only test

The Azure web container handled **1,800 requests in 300 seconds with zero unexpected responses**. The test sent bursts of 2, 4 and 8 requests per second. Latency is measured inside the VM, excluding Vercel and the public network.

| Route | Requests | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|
| Homepage | 450 | 14.11 | 32.17 | 56.27 |
| Liveness | 450 | 12.34 | 25.81 | 49.67 |
| PostgreSQL readiness | 435 | 13.45 | 30.41 | 54.25 |
| Workspace without a session (expected 401) | 435 | 12.21 | 24.86 | 51.04 |
| Protected operational readiness | 30 | 18.12 | 36.49 | 77.70 |

All five monitored containers reported zero restarts. Sampled web RSS rose from 125 to 204 MiB. A longer soak is needed to assess memory stability. The test did not load the generation endpoint or establish maximum chat throughput.

### Additional verification

| Area | Evidence |
| --- | --- |
| Website | 101 passing tests, TypeScript check and Next.js build |
| RAG integration | 73 RAG tests; 11 cloud integration checks using persistent Chroma and Gemini |
| Knowledge service | 49 passed in the isolated deployment image, including two Chroma transport checks run separately |
| Supply-chain check | `npm audit` reported zero known vulnerabilities after Next.js 16.4.6 |
| Backup | Encrypted upload/read-back checksum and isolated PostgreSQL restore |

Operational health is exposed at `/api/health`. Backups run nightly at 03:00 IST and retain seven days of encrypted snapshots. See [Cloud hosting](docs/CLOUD_HOSTING.md) for recovery steps, cost context and known limits.

This is a small single-VM deployment. It does not claim high availability, sustained Gemini throughput, a complete VM-loss recovery drill, or guaranteed third-party model uptime.

</details>

## Run locally

Requirements: Node.js, PostgreSQL, Python and Docker. Copy the documented server settings from [`.env.example`](.env.example) into ignored local configuration; never commit credentials.

```powershell
npm ci
npm run db:setup
npm run dev
```

In a second terminal, run the background worker:

```powershell
npm run worker
```

For the full local RAG stack, follow [Website, RAG and Chroma integration](docs/WEBSITE_RAG_INTEGRATION.md). It documents the required knowledge service, local embedding/reranking models and server-only Gemini configuration.

## Useful commands

```powershell
npm run check
npm test
npm run build
node scripts/verify-rag-integration.ts
```

The RAG verification script uses disposable identities and removes its own test data. Run it only against a controlled environment with the ordinary worker stopped, as described in the integration guide.

## SiteSage chat launcher

The floating Jigglypuff opens setup help on the landing page and the signed-in workspace chat after login. To use RAG on the landing page, publish a SiteSage product guide for the landing origin and set NEXT_PUBLIC_SITESAGE_HELP_WIDGET_ID to the site parameter from its installation URL before building. The sprite is supplied by [PokéAPI sprites](https://github.com/PokeAPI/sprites/blob/master/sprites/pokemon/39.png).

## Project scope

Workspace chat uses sign-in. To add visitor chat, import a resource in Sources, add its evidence to the draft, enable RAG in Settings, then review, approve and publish the version. After synchronization, open Settings → Add chat to your website. Enter your HTTPS website origin, enable the version and paste its script into your site-wide layout. A new approval requires enabling that version for visitors. Disable visitor chat in Settings to withdraw the installation.

## Documentation

- [Engineering audit, limitations and rollout plan](docs/ENTERPRISE_AUDIT.md)

- [Cloud hosting and operations](docs/CLOUD_HOSTING.md)
- [Website, RAG and Chroma integration](docs/WEBSITE_RAG_INTEGRATION.md)
- [RAG configuration and calibration](docs/RAG_FINAL_CONFIGURATION.md)
- [Implementation history and checks](plan.md)
- [Security and verification evidence](docs/CLOUD_HOSTING_VERIFICATION.json)

## Scaling and recovery lab

The [historical verification](#deployment-and-verification) covers the earlier release. The SQL scaling and synthetic retrieval benchmarks below are isolated experiments.

```mermaid
flowchart TD
  A[Authenticated API] --> B[(PostgreSQL jobs)]
  B --> C[Bounded import workers]
  C --> D[Evidence for review]
  D --> E{Owner approves publication?}
  E -->|Yes| F[(Version and delivery event)]
  E -->|No| D
  F --> G[Single knowledge writer]
  G --> H[Verify staged Chroma batches]
  H --> I[Publish snapshot pointer]
  I --> J[Hybrid search and parent reranking]
  J --> K[Generate and recheck authorization]
```

### Claim and publication pseudocode

```text
for each tenant in rotating order, with bounded concurrency
    skip if another claim holds this tenant or its slots are full
    claim an eligible row with SKIP LOCKED and a fresh lease
    renew while extracting, accept evidence only with a valid token
on approved delivery
    reject stale generation or conflicting digest
    write missing scoped IDs in batches of 64
    verify all batches before switching the active snapshot
    acknowledge only if generation, token and expiry still match
on chat
    retrieve only the authorized approved snapshot
    recheck access and generation before returning the answer
```

[Audit and measurements](docs/SCALABILITY_REPORT.md) · [Retrieval](docs/RETRIEVAL_EVALUATION.md) · [Failures](docs/FAILURE_RECOVERY.md) · [Recovery drill](docs/DISASTER_RECOVERY.md) · [Staging](docs/INFRASTRUCTURE.md) · [Design decisions](docs/ENGINEERING_TRADEOFFS.md)
