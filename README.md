# SiteSage

> Turn website content, repositories and documents into reviewed, evidence-backed answers.

[Open SiteSage](https://portfolioai-mu.vercel.app) · [Cloud operations](docs/CLOUD_HOSTING.md) · [RAG integration](docs/WEBSITE_RAG_INTEGRATION.md)

SiteSage is an authenticated knowledge workspace for any website. It turns scattered website pages, repositories and documents into a reviewed knowledge base and makes only approved information available to a private, cited AI chat.

## Built for a live knowledge workflow

SiteSage connects the full lifecycle of trustworthy website chat: identity, source ingestion, evidence review, immutable approvals, asynchronous indexing, retrieval, answer generation, deletion, monitoring and backups. Each stage has a clear boundary: raw source material stays private, owners control what is published, and chat answers are restricted to the latest synchronized approved version.

The result is a deployed application with the operational pieces needed for real use: workspace isolation, server-side credentials, job recovery, health checks, encrypted backups, restore verification, and a live deployment behind HTTPS. The implementation is documented with automated checks and end-to-end verification rather than treating the interface alone as the product.

## What it does

- Imports website pages, GitHub documentation and uploaded documents.
- Extracts evidence with provenance, supports review/editing, and creates immutable approved versions.
- Builds a private Chroma vector index only from approved content.
- Answers with calibrated parent-child retrieval, hybrid ranking and cross-encoder reranking.
- Shows source citations and clearly distinguishes unavailable knowledge from a model/service error.
- Gives each user their own workspace, sources, versions, audit trail and chat access.
- Supports Google sign-in and optional passkeys.
- Exports approved knowledge as JSON or Markdown, with restores returning to a reviewable draft.
- Removes source content from the application and queues the matching vector purge when a source or account is erased.

## Knowledge-backed chat

Chat uses an approval-first RAG pipeline, so imported material cannot become answerable knowledge until the website owner reviews and publishes it. Approved snapshots are transformed into a private Chroma index with parent-child chunking: compact child chunks find relevant passages, while their parent context is used to preserve complete meaning in the answer.

Retrieval combines dense vector similarity with lexical search through calibrated reciprocal-rank fusion. Candidate parents are deduplicated and reranked with a pinned cross-encoder before Gemini receives the selected evidence. Answers return citations to approved sections, recheck that the queried snapshot is still active, and use a clear fallback when the knowledge base cannot support a response. The pipeline also handles provider failures separately, so a temporary model outage is never presented as missing information.

## Workspace and website features

SiteSage is a Next.js and React web application for multi-workspace knowledge management. Users sign in with Google and can add passkeys, then import website pages, GitHub documentation and documents into an evidence-backed review flow. They can edit drafts, compare changes against the last approved version, publish immutable versions, export JSON or Markdown, and see audit history across their workspace.

The frontend includes a responsive dashboard, private chat in Overview and Settings, accessible keyboard/focus states, preserved motion controls, a branded landing page and a polished sign-in experience. The public-facing site includes canonical metadata, Open Graph and Twitter previews, sitemap generation, `robots.txt`, and an indexability switch so search crawling is deliberately controlled.

## Hosted service and safeguards

The application runs on Azure as a Docker Compose stack containing the Next.js web app, background worker, PostgreSQL database, Chroma vector database, knowledge service and Caddy HTTPS proxy. Vercel provides the public route to the Azure application, while PostgreSQL, Chroma and the knowledge API remain private to the container network. Secrets and model credentials remain on the server instead of being exposed to the browser.

The deployment uses separate database roles, health checks, container restart policies, capped logs and scoped maintenance access. A nightly job takes an encrypted snapshot of the database, files, vector state and service configuration, uploads it to private Azure Blob Storage through a managed identity, and retains seven days of backups. Upload/read-back checksum verification and an isolated database restore have been completed, and live checks have covered sign-in, ingestion, approval, indexing, cited answers, fallback behavior and deletion workflows.

## Connected system flow

```mermaid
flowchart TD
  U[Website owner] --> S[Google sign-in or passkey]
  S --> W[Private SiteSage workspace]
  W --> I[Add a website, GitHub source, or document]
  I --> X[Background worker extracts evidence]
  X --> R[Review, edit, and compare the draft]
  R --> A[Approve an immutable version]
  A --> P{Publish for chat?}
  P -- No --> E[Export or keep private]
  P -- Yes --> O[Durable delivery outbox]
  O --> K[Knowledge service indexes approved snapshot]
  K --> C[(Private Chroma index)]
  W --> Q[Ask a question]
  Q --> G[Retrieve, rerank, and ground with approved context]
  C --> G
  G --> M[Gemini generates cited answer]
  M --> W
```

Drafts, raw imports and un-published approvals are not chat knowledge. Publishing is an explicit owner decision, and the worker records whether the precise approved version reached the index before chat can use it.

## What users see

The public landing page explains the workflow and directs a user to Google sign-in. After authentication, the dashboard opens with a clear sequence: add sources, inspect captured evidence, edit a knowledge draft, approve a version, then enable private chat. The Overview and Settings screens show the chat experience; Sources, Review and Versions keep the supporting evidence and publishing history visible.

```mermaid
flowchart LR
  A[Landing page] --> B[Google sign-in]
  B --> C[Workspace overview]
  C --> D[Sources: add website, GitHub, or document]
  D --> E[Review: verify and edit evidence]
  E --> F[Versions: approve and publish]
  F --> G[Overview or Settings: ask questions]
  G --> H[Cited answer or clear no-data fallback]
```

Users can also download approved knowledge as JSON or Markdown, view audit activity, configure chat preferences, add passkeys, retry failed imports, detach sources, and request source or account erasure.

## How answers are created

```mermaid
flowchart TD
  Q[Authenticated question] --> A[Confirm workspace access and active approval]
  A --> B[Retrieve child chunks from Chroma]
  B --> C[Hybrid rank: dense + lexical RRF]
  C --> D[Deduplicate and rerank parent context]
  D --> E{Sufficient approved context?}
  E -- No --> F[Clear knowledge-base fallback]
  E -- Yes --> G[Gemini answer with citations]
  G --> H[Recheck access and snapshot]
  H --> I[Return answer]
```

The retrieval policy uses 48-token child chunks with a 12-token overlap, parent-context reranking, a 256-token embedding admission limit, calibrated hybrid fusion, and a pinned cross-encoder. Query expansion and semantic pre-filtering remain disabled because calibration did not show an improvement.

## Hosting layout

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

## Security and data controls

- API keys and RAG credentials stay server-side; no browser receives a database, Chroma or Gemini key.
- PostgreSQL uses separate runtime, identity, worker and administrator roles.
- Each request is scoped to the authenticated workspace; chat also rechecks membership and the exact approved snapshot after generation.
- Publishing, source removal and account removal are durable background jobs with leases, retries and receipt tracking.
- The knowledge bridge permits the website only to index, query, inspect status and purge the approved-profile dataset.
- Backup archives use AES-256-CBC with PBKDF2 and are uploaded using an Azure managed identity to a private Blob container.
- Logs are capped per service, containers restart automatically, and temporary SSH access is restricted to the operator's IP then removed.

## Deployment and verification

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

- [Cloud hosting and operations](docs/CLOUD_HOSTING.md)
- [Website, RAG and Chroma integration](docs/WEBSITE_RAG_INTEGRATION.md)
- [RAG configuration and calibration](docs/RAG_FINAL_CONFIGURATION.md)
- [Implementation history and checks](plan.md)
- [Security and verification evidence](docs/CLOUD_HOSTING_VERIFICATION.json)

## Scaling and recovery lab

The [live verification results](#deployment-and-verification) above cover the deployed release. The SQL scaling and synthetic retrieval benchmarks below are isolated experiments.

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
