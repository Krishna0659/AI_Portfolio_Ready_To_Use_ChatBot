"""Called under the single knowledge writer lock, before pointer publication."""
from collections import OrderedDict
import hashlib
import os
import json
import logging
import time
from fastapi import HTTPException
from execution import remaining


# Access is serialized by the KB operation lock. Keep only digests as input keys.
_cache = OrderedDict()


def cached(key):
    entry = _cache.get(key)
    hit = entry is not None and time.monotonic() < entry[0]
    logging.getLogger('uvicorn.error').info('cache=%s hit=%d', key[2], hit)
    if hit:
        _cache.move_to_end(key)
        return entry[1]
    _cache.pop(key, None)


def remember(key, value):
    _cache[key] = (time.monotonic()+120, value)
    _cache.move_to_end(key)
    while len(_cache) > 256:
        _cache.popitem(last=False)


def clear_profile(tenant, profile):
    for key in list(_cache):
        if key[:2] == (tenant, profile):
            del _cache[key]


def vectors_for(model, unique, meta):
    if os.getenv('KB_CACHE') != '1':
        return dict(zip(unique, model.encode(unique, normalize_embeddings=True).tolist(), strict=True))
    keys = {text: (meta['tenant_id'], meta['profile_id'], 'vector', meta['embedding_model'],
                   meta['preprocessing_version'], hashlib.sha256(text.encode()).digest()) for text in unique}
    lookup = {text: cached(key) for text, key in keys.items()}
    new = [text for text in unique if lookup[text] is None]
    if new:
        for text, vector in zip(new, model.encode(new, normalize_embeddings=True).tolist(), strict=True):
            remember(keys[text], vector)
            lookup[text] = vector
    return lookup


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
            lookup = vectors_for(model, unique, metadata[missing[0]])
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
