# Retrieval evaluation

Run from the repository root with Python 3.13, numpy, fastapi and psutil, OPENBLAS_NUM_THREADS=1.

```sh
python services/knowledge-base/scale_eval.py
python services/knowledge-base/scale_corpus.py
```

[Raw results](evidence/offline.json) use real ranking.lexical, ranking.fuse and parent_retrieval.rerank_parents. The embedder is a 128-bin token hash with a database synonym. Pair scores are deterministic cosine transforms. No real encoder, provider, storage, HTTP, or access control runs. Each of four answerable questions maps to exact passage indices, including a two-document question. Two negatives cover absent knowledge and a request about another tenant. The second is a relevance probe only. Use the authorization suite for enforcement.

| Method | Recall@3 | MRR@3 | nDCG@3 | Returned passage precision | Empty on negatives |
|---|---:|---:|---:|---:|---:|
| dense | 0.75 | 0.75 | 0.75 | 0.3333 | 0 |
| lexical | 1 | 1 | 1 | 0.5417 | 1 |
| hybrid | 1 | 1 | 1 | 0.4167 | 0 |
| reranked | 0.75 | 0.75 | 0.75 | 0.3333 | 0 |

Scores are macro means. Empty output measures retrieval abstention only. Passage precision cannot establish generated citation correctness. The tiny lexical-friendly dataset and fake reranker cannot justify threshold changes. Keep deployed policy, no caching. Before recalibration, run the existing held-out RAG evaluation and adjudicate every citation against its approved parent.

Timing arrays give p50/p95/p99 milliseconds for dense, lexical, combined hybrid, reranking alone and full retrieval. Each setting runs 120 requests; timing starts inside the executor, excluding submission wait. At ten threads hybrid p95 was 146.677 ms and reranking alone 362.732 ms. Concurrent runs compete for the Python interpreter. CPU seconds are process-wide and RAM is sampled at exit, not peak.
