"""Called under the single knowledge writer lock, before pointer publication."""
import json
import logging
import time
from fastapi import HTTPException
from execution import remaining


def stage(col, model, ids, documents, metadata, inputs, resume):
    started = time.monotonic()
    written = 0
    for start in range(0, len(ids), 64):
        remaining()
        batch = ids[start:start + 64]
        existing = set(col.get(ids=batch, include=[])['ids']) if resume else set()
        missing = [start+i for i, key in enumerate(batch) if key not in existing]
        if missing:
            # Exact duplicate embedding inputs share computation only inside this batch.
            unique = list(dict.fromkeys(inputs[i] for i in missing))
            vectors = model.encode(unique, normalize_embeddings=True).tolist()
            lookup = dict(zip(unique, vectors, strict=True))
            remaining()
            col.upsert(ids=[ids[i] for i in missing],
                       documents=[documents[i] for i in missing],
                       metadatas=[metadata[i] for i in missing],
                       embeddings=[lookup[inputs[i]] for i in missing])
            written += len(missing)
        if set(col.get(ids=batch, include=[])['ids']) != set(batch):
            raise HTTPException(503, 'incomplete staged index')
    logging.getLogger('uvicorn.error').info(json.dumps(dict(
        event='index_staged', rows=len(ids), written=written,
        elapsed_ms=round((time.monotonic()-started)*1000, 2))))
