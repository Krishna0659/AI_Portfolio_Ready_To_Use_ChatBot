from __future__ import annotations

import hashlib
import json
import os
import threading
import hmac
import asyncio
import time
import shutil
from functools import wraps
from pathlib import Path
from typing import Literal

import chromadb
import httpx
from chroma_transport import configure_transport
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from starlette.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from execution import EmbeddingWorker, acquire, deadline, remaining
from credentials import read_grants
from ranking import lexical, fuse
from quotas import check_storage, TenantRateLimit
from staging import stage, cached, remember, clear_profile
from parent_retrieval import child_records, rerank_parents, retrieval_policy

DATA_DIR = Path(os.getenv("KB_DATA_DIR", "/data"))
STATE_PATH = DATA_DIR / "index-state.json"
COLLECTION_NAME = os.getenv("KB_COLLECTION", "portfolioai-approved-v1")
MODEL_NAME = os.getenv("KB_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
API_KEY = os.getenv("KB_API_KEY", "change-me")
MAX_FACTS = int(os.getenv("KB_MAX_FACTS", "2000"))
GRANTS = read_grants()
PREPROCESSING_VERSION = 'approved-subject-section-fact-v1'
tenant_rate_limit = TenantRateLimit()


class BodyLimit:
    def __init__(self, app):
        self.app = app
        self.active = 0
        self.max_active = 16
        self.body_timeout = 10
        self.request_timeout = 60

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        if self.active >= self.max_active:
            return await JSONResponse({'detail': 'service busy'}, status_code=503, headers={'Retry-After': '1'})(scope, receive, send)
        self.active += 1
        try:
            await self.handle(scope, receive, send)
        finally:
            self.active -= 1

    async def handle(self, scope, receive, send):
        body = bytearray()
        body_deadline = time.monotonic() + self.body_timeout
        while True:
            try:
                message = await asyncio.wait_for(receive(), timeout=max(0, body_deadline - time.monotonic()))
            except asyncio.TimeoutError:
                return await JSONResponse({'detail': 'request body timed out'}, status_code=408)(scope, receive, send)
            if message['type'] == 'http.disconnect':
                return
            body.extend(message.get('body', b''))
            if len(body) > 1_048_576:
                return await JSONResponse({'detail': 'request exceeds 1 MiB'}, status_code=413)(scope, receive, send)
            if not message.get('more_body', False):
                break
        delivered = False
        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
        token = deadline.set(time.monotonic() + self.request_timeout)
        started = False
        async def tracked_send(message):
            nonlocal started
            if message['type'] == 'http.response.start':
                started = True
            await send(message)
        try:
            await asyncio.wait_for(self.app(scope, replay, tracked_send), timeout=self.request_timeout)
        except asyncio.TimeoutError:
            if not started:
                await JSONResponse({'detail': 'operation deadline exceeded; check status before retrying'}, status_code=504)(scope, replay, send)
        finally:
            deadline.reset(token)

app = FastAPI(title="PortfolioAI Knowledge Base", version="1.0.0")
app.add_middleware(BodyLimit)


@app.exception_handler(httpx.TransportError)
async def transport_unavailable(request, exc):
    return JSONResponse({'detail': 'knowledge base temporarily unavailable; retry the same operation payload'},
                        status_code=503, headers={'Retry-After': '1'})


lock = threading.RLock()
client: chromadb.HttpClient | None = None
collection = None
embedder: EmbeddingWorker | None = None


class Fact(BaseModel):
    section: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=4000)
    source_label: str | None = Field(default=None, max_length=200)
    fact_id: str = Field(min_length=1, max_length=120)


class IndexRequest(BaseModel):
    subject: str = Field(default="", max_length=120)
    operation: Literal["index"] = "index"
    tenant_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    profile_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    profile_version: int = Field(ge=1)
    generation: int = Field(ge=1)
    contract_version: Literal["approved-profile-v1"] = "approved-profile-v1"
    embedding_model: str = Field(default=MODEL_NAME, min_length=1, max_length=200)
    facts: list[Fact] = Field(min_length=1, max_length=MAX_FACTS)

    @field_validator("facts")
    @classmethod
    def unique_fact_ids(cls, facts: list[Fact]) -> list[Fact]:
        ids = [fact.fact_id for fact in facts]
        if len(ids) != len(set(ids)):
            raise ValueError("fact_id values must be unique")
        return facts


class ChunkMetadata(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    tenant_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,100}$')
    profile_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,100}$')
    document_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,100}$')
    document_version: int = Field(ge=1)
    generation: int = Field(ge=1)
    chunk_id: str = Field(min_length=1, max_length=133)
    section: str = Field(min_length=1, max_length=500)
    source_type: str = Field(min_length=1, max_length=200)
    source_label: str = Field(min_length=1, max_length=200)
    embedding_model: str = Field(min_length=1, max_length=200)
    content_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    source_content_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    pipeline_version: Literal['rag-prep-v1', 'rag-prep-v2']
    chunking_version: Literal['sections-4000-v1', 'section-parents-4000-v2']
    extractor_version: Literal['rag-extract-v1', 'rag-extract-v2']


class Chunk(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    text: str = Field(min_length=1, max_length=4000)
    metadata: ChunkMetadata


class RagIndexRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    subject: str = Field(default='', max_length=120)
    operation: Literal['index'] = 'index'
    tenant_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,100}$')
    profile_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,100}$')
    profile_version: int = Field(ge=1)
    generation: int = Field(ge=1)
    contract_version: Literal['rag-chunks-v1']
    embedding_model: str = Field(min_length=1, max_length=200)
    preprocessing_version: Literal['approved-subject-section-fact-v1', 'parent-retrieval-v3']
    chunks: list[Chunk] = Field(min_length=1, max_length=MAX_FACTS)

    @model_validator(mode='after')
    def consistent_chunks(self):
        seen, documents = set(), {}
        for chunk in self.chunks:
            meta = chunk.metadata
            if self.preprocessing_version=='parent-retrieval-v3' and (meta.pipeline_version,meta.chunking_version)!=('rag-prep-v2','section-parents-4000-v2'):
                raise ValueError('parent preprocessing requires v2 preparation')
            if (meta.tenant_id, meta.profile_id, meta.generation, meta.embedding_model) != (
                    self.tenant_id, self.profile_id, self.generation, self.embedding_model):
                raise ValueError('chunk scope/model mismatch')
            identity = hashlib.sha256(json.dumps([meta.chunking_version, meta.section, chunk.text], ensure_ascii=False).encode()).hexdigest()
            if meta.chunk_id != f'{meta.document_id}:{identity[:32]}' or meta.content_hash != hashlib.sha256(chunk.text.encode()).hexdigest():
                raise ValueError('chunk hash mismatch')
            if meta.chunk_id in seen:
                raise ValueError('duplicate chunk ID')
            seen.add(meta.chunk_id)
            provenance = (meta.document_version, meta.source_content_hash, meta.source_type, meta.source_label)
            if documents.setdefault(meta.document_id, provenance) != provenance:
                raise ValueError('conflicting document provenance')
        return self

    @property
    def facts(self):
        # Reuse the atomic snapshot lifecycle; storage/embedding ownership stays here.
        return [Fact.model_construct(section=c.metadata.section, text=c.text,
                                     source_label=c.metadata.source_label, fact_id=c.metadata.chunk_id)
                for c in self.chunks]


class PurgeRequest(BaseModel):
    operation: Literal["purge"] = "purge"
    tenant_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    profile_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    generation: int = Field(ge=1)


class ReconcileRequest(BaseModel):
    tenant_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    profile_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")


class QueryRequest(BaseModel):
    rerank: bool = Field(default=True, strict=True)
    mode: Literal['dense', 'lexical', 'hybrid'] = 'dense'
    tenant_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    profile_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    contract_version: Literal['rag-chunks-v1'] | None = None
    generation: int | None = Field(default=None, ge=1, strict=True)
    profile_version: int | None = Field(default=None, ge=1, strict=True)
    embedding_model: str | None = Field(default=None, min_length=1, max_length=200)
    preprocessing_version: Literal['approved-subject-section-fact-v1', 'parent-retrieval-v3'] | None = None
    snapshot: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')

    @model_validator(mode='after')
    def complete_rag_scope(self):
        values = (self.contract_version, self.generation, self.profile_version,
                  self.embedding_model, self.preprocessing_version, self.snapshot)
        if any(v is not None for v in values) and any(v is None for v in values):
            raise ValueError('complete RAG retrieval scope required')
        return self


def require_key(x_kb_api_key: str | None = Header(default=None)) -> None:
    if not x_kb_api_key or not hmac.compare_digest(x_kb_api_key.encode(), API_KEY.encode()) or API_KEY == "change-me":
        raise HTTPException(status_code=401, detail="invalid knowledge-base credentials")


async def require_scope(request: Request, x_kb_api_key: str | None = Header(default=None)):
    digest = hashlib.sha256((x_kb_api_key or '').encode()).hexdigest()
    try:
        grants = read_grants() if (DATA_DIR / 'caller-grants.json').exists() else GRANTS
    except (OSError, ValueError):
        raise HTTPException(503, 'caller authorization configuration unavailable')
    grant = grants.get(digest)
    if not grant:
        raise HTTPException(status_code=401, detail="invalid caller credentials")
    operation = request.url.path.rsplit('/', 1)[-1]
    try:
        data = dict(request.query_params) if request.method == 'GET' else await request.json()
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail="invalid JSON body")
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="expected object")
    if not isinstance(data.get('tenant_id'), str) or not isinstance(data.get('profile_id'), str):
        raise HTTPException(status_code=422, detail="tenant_id and profile_id must be strings")
    allowed_profiles = grant.get('profiles', {})
    # Only explicitly provisioned server credentials may span workspace tenants.
    profiles = allowed_profiles.get(data.get('tenant_id'), allowed_profiles.get('*', []))
    if operation not in grant.get('operations', []) or (data.get('profile_id') not in profiles and '*' not in profiles):
        raise HTTPException(status_code=403, detail="caller scope denied")
    tenant_rate_limit.check(data['tenant_id'], operation)


def load_state() -> dict[str, dict[str, int]]:
    if not STATE_PATH.exists():
        return {}
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def save_state(state: dict[str, dict[str, int]]) -> None:
    tmp = STATE_PATH.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(state, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(STATE_PATH)
    if os.name != 'nt':
        directory = os.open(DATA_DIR, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def serialized(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        with acquire(lock):
            return fn(*args, **kwargs)
    return wrapped


def cleanup_snapshots(col, tenant_id, profile_id, snapshot, generation=None):
    """Caller holds the write lock; only remove records outside the active snapshot."""
    where = {"$and": [{"tenant_id": tenant_id}, {"profile_id": profile_id}]}
    offset = 0
    for _ in range(50):
        page = col.get(where=where, limit=200, offset=offset, include=['metadatas'])
        if not page['ids']:
            return False
        stale = [record_id for record_id, meta in zip(page['ids'], page['metadatas'])
                 if (meta.get('snapshot') != snapshot if snapshot is not None
                     else meta.get('generation') != generation)]
        if stale:
            col.delete(ids=stale)
        offset += len(page['ids']) - len(stale)
    return True


def finish_index(col, req, current):
    try:
        pending = cleanup_snapshots(col, req.tenant_id, req.profile_id, current['snapshot'])
    except Exception:
        # Activation is already committed. Exact replay retries cleanup.
        pending = True
    return {"status": "indexed", **current, "profile_id": req.profile_id, "cleanup_pending": pending}


@serialized
def resources():
    global client, collection, embedder
    if client is None:
        configure_transport()
        try:
            client = chromadb.HttpClient(host=os.getenv("CHROMA_HOST", "chroma"), port=int(os.getenv("CHROMA_PORT", "8000")))
        except Exception as exc:
            raise HTTPException(status_code=503, detail="knowledge base connection unavailable", headers={'Retry-After': '1'}) from exc
    if collection is None:
        collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine", "contract_version": "approved-profile-v1", "embedding_model": MODEL_NAME},
        )
    if embedder is None:
        embedder = EmbeddingWorker(os.getenv("KB_MODEL_PATH", MODEL_NAME))
    return collection, embedder


@app.get("/health/live")
def live():
    return {"status": "live"}


@app.get("/health/probe")
def probe(x_probe_key: str | None = Header(default=None)):
    expected = os.getenv('KB_PROBE_KEY', '')
    if len(expected) < 32 or not x_probe_key or not hmac.compare_digest(expected.encode(), x_probe_key.encode()):
        raise HTTPException(404, 'not found')
    return ready(None)


@app.get("/health/ready")
def ready(_: None = Depends(require_key)):
    try:
        col, _ = resources()
        col.count()
        return {"status": "ready", "collection": COLLECTION_NAME, "embedding_model": MODEL_NAME}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="knowledge base is not ready") from exc


@app.post("/v1/index", dependencies=[Depends(require_scope)])
def index(req: IndexRequest | RagIndexRequest):
    key = f"{req.tenant_id}:{req.profile_id}"
    with acquire(lock):
        state = load_state()
        current = state.get(key)
        digest = hashlib.sha256(json.dumps(req.model_dump(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if req.embedding_model != MODEL_NAME:
            raise HTTPException(status_code=409, detail="embedding model mismatch")
        if current and current.get("purged") and req.generation <= current["generation"]:
            raise HTTPException(status_code=409, detail="stale profile generation after purge")
        if current and req.generation <= current["generation"]:
            if req.generation < current["generation"] or req.profile_version < current["profile_version"]:
                raise HTTPException(status_code=409, detail="stale profile generation")
            if current.get("snapshot") != digest:
                raise HTTPException(status_code=409, detail="generation payload conflict; use a new generation")
            col, _ = resources()
            return finish_index(col, req, current)
        if current and req.profile_version < current["profile_version"]:
            raise HTTPException(status_code=409, detail="stale profile version")
        staged = (current or {}).get('pending')
        if staged and (req.generation < staged['generation'] or
                       (req.generation == staged['generation'] and staged['snapshot'] != digest)):
            raise HTTPException(409, 'pending generation payload conflict')
        check_storage(state, req.tenant_id, req.profile_id, len(req.facts))
        check_disk_space()
        col, model = resources()
        resume = bool(staged and staged['snapshot'] == digest)
        if staged and not resume:
            # Remove only IDs belonging to the recorded interrupted stage.
            col.delete(where={'$and': [{'tenant_id': req.tenant_id}, {'profile_id': req.profile_id}, {'snapshot': staged['snapshot']}]})
        state[key] = {**(current or {'generation': 0, 'profile_version': 0, 'count': 0}),
                      'pending': {'generation': req.generation, 'snapshot': digest}}
        save_state(state)
        ids = [f"{req.tenant_id}:{req.profile_id}:{digest}:{fact.fact_id}" for fact in req.facts]
        documents = [fact.text for fact in req.facts]
        metadata = [
            {
                "tenant_id": req.tenant_id,
                "profile_id": req.profile_id,
                "profile_version": req.profile_version,
                "generation": req.generation,
                "snapshot": digest,
                "fact_id": fact.fact_id,
                "section": fact.section,
                "source_label": fact.source_label or "approved-profile",
                "content_hash": hashlib.sha256(fact.text.encode()).hexdigest(),
                "embedding_model": req.embedding_model,
                "contract_version": req.contract_version,
                "preprocessing_version": PREPROCESSING_VERSION,
            }
            for fact in req.facts
        ]
        if isinstance(req, RagIndexRequest):
            for stored, chunk in zip(metadata, req.chunks):
                stored.update(chunk.metadata.model_dump())
        embedding_inputs = [f"Profile: {req.subject}\nSection: {fact.section}\n{fact.text}" for fact in req.facts]
        if isinstance(req,RagIndexRequest) and req.preprocessing_version == 'parent-retrieval-v3':
            for meta in metadata:
                meta['preprocessing_version']=req.preprocessing_version
            children=child_records(ids,documents,metadata,req.subject)
            if not children or len(children)>MAX_FACTS:
                raise HTTPException(422,'child snapshot exceeds retrieval capacity')
            check_storage(state,req.tenant_id,req.profile_id,len(children))
            ids,documents,metadata,embedding_inputs=map(list,zip(*children))
        stage(col, model, ids, documents, metadata, embedding_inputs, resume)
        remaining()
        state[key] = {"profile_version": req.profile_version, "generation": req.generation, "count": len(ids), "snapshot": digest,
                      "preprocessing_version": PREPROCESSING_VERSION}
        if isinstance(req, RagIndexRequest):
            state[key].update(embedding_model=req.embedding_model, contract_version=req.contract_version,
                              pipeline_version=req.chunks[0].metadata.pipeline_version,preprocessing_version=req.preprocessing_version,
                              parent_count=len(req.chunks))
        save_state(state)
        return finish_index(col, req, state[key])


def check_disk_space():
    # Reserve headroom for state/tombstone writes. This is admission control,
    # not a filesystem quota or a guarantee against other disk writers.
    paths = [DATA_DIR]
    if os.getenv('KB_CHROMA_DATA_DIR'):
        paths.append(Path(os.environ['KB_CHROMA_DATA_DIR']))
    try:
        if any(shutil.disk_usage(path).free < 512 * 1024 * 1024 for path in paths):
            raise HTTPException(507, 'insufficient storage headroom')
    except OSError as exc:
        raise HTTPException(503, 'storage capacity unavailable') from exc


@app.post('/v1/reconcile', dependencies=[Depends(require_scope)])
@serialized
def reconcile(req: ReconcileRequest):
    current = load_state().get(f'{req.tenant_id}:{req.profile_id}')
    if not current:
        # Missing state could mean a lost state file; never guess which data to delete.
        raise HTTPException(404, 'profile index state not found')
    if not current.get('purged') and not current.get('snapshot') and 'generation' not in current:
        raise HTTPException(503, 'profile index state incomplete')
    col, _ = resources()
    if current.get('pending') and current.get('generation') == 0:
        col.delete(where={'$and': [{'tenant_id': req.tenant_id}, {'profile_id': req.profile_id},
                                 {'snapshot': current['pending']['snapshot']}]})
        pending = False
    elif current.get('purged'):
        col.delete(where={'$and': [{'tenant_id': req.tenant_id}, {'profile_id': req.profile_id}]})
        pending = False
    else:
        pending = cleanup_snapshots(col, req.tenant_id, req.profile_id,
                                    current.get('snapshot'), current.get('generation'))
    return {'status': 'reconciled', 'cleanup_pending': pending}


@app.get("/v1/status", dependencies=[Depends(require_scope)])
def status(tenant_id: str, profile_id: str):
    key = f"{tenant_id}:{profile_id}"
    with acquire(lock):
        state = load_state()
        current = state.get(key)
        if not current:
            raise HTTPException(status_code=404, detail="profile index state not found")
        return {"status": "ok", "tenant_id": tenant_id, "profile_id": profile_id, **current}


@app.post("/v1/purge", dependencies=[Depends(require_scope)])
def purge(req: PurgeRequest):
    key = f"{req.tenant_id}:{req.profile_id}"
    with acquire(lock):
        state = load_state()
        current = state.get(key)
        if current and req.generation < max(current["generation"], current.get('pending', {}).get('generation', 0)):
            raise HTTPException(status_code=409, detail="stale purge generation")
        # Existing profiles can always be withdrawn, even if limits were lowered.
        if current is None:
            check_storage(state, req.tenant_id, req.profile_id, None)
        state[key] = {"generation": req.generation, "profile_version": current.get("profile_version", 0) if current else 0, "purged": True, "count": 0}
        save_state(state)
        clear_profile(req.tenant_id, req.profile_id)
        col, _ = resources()
        col.delete(where={"$and": [{"tenant_id": req.tenant_id}, {"profile_id": req.profile_id}]})
        return {"status": "purged", "profile_id": req.profile_id}


@app.post("/v1/query", dependencies=[Depends(require_scope)])
@serialized
def query(req: QueryRequest):
    current = load_state().get(f"{req.tenant_id}:{req.profile_id}")
    if not current or current.get("purged") or current.get('generation') == 0:
        if req.contract_version:
            raise HTTPException(404, 'profile unavailable')
        return {"results": []}
    if req.contract_version:
        if any(current.get(key) != getattr(req, key) for key in (
                'generation', 'profile_version', 'snapshot', 'contract_version',
                'embedding_model', 'preprocessing_version')) or req.embedding_model != MODEL_NAME:
            raise HTTPException(409, 'retrieval scope or model version mismatch')
    elif current.get('preprocessing_version')=='parent-retrieval-v3':
        raise HTTPException(409,'parent snapshots require complete RAG scope')
    filters = [{"tenant_id": req.tenant_id}, {"profile_id": req.profile_id}]
    if current.get("snapshot"):
        filters.append({"snapshot": current["snapshot"]})
    else:
        filters.append({"generation": current["generation"]})
    cache_key = None
    if req.preprocessing_version == 'parent-retrieval-v3' and os.getenv('KB_CACHE') == '1':
        cache_key = (req.tenant_id, req.profile_id, 'results',
                     hashlib.sha256(req.model_dump_json().encode()).digest())
        hit = cached(cache_key)
        if hit is not None:
            return hit
    col, model = resources()
    result = {'ids': [[]]}
    rows = []
    dense_count, lexical_count = 0, 0
    if req.mode != 'lexical':
        vector = model.encode([req.query], normalize_embeddings=True).tolist()
        result = col.query(
            query_embeddings=vector,
            n_results=20 if req.mode == 'hybrid' or req.preprocessing_version=='parent-retrieval-v3' else req.top_k,
            where={"$and": filters},
            include=["documents", "metadatas", "distances"],
        )
        for doc, meta, distance in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
            rows.append({"text": doc, "metadata": meta, "distance": distance})
        dense_count = len(rows)
    if req.mode in {'lexical', 'hybrid'}:
        corpus = col.get(where={"$and": filters}, limit=MAX_FACTS + 1, include=['documents', 'metadatas'])
        if len(corpus['ids']) > MAX_FACTS:
            raise HTTPException(status_code=503, detail='profile exceeds hybrid retrieval limit')
        ranked = lexical(req.query, [meta['section'] + ' ' + doc for meta, doc in zip(corpus['metadatas'], corpus['documents'])])[:20]
        lexical_count = len(ranked)
        lexical_ids = [corpus['ids'][i] for i in ranked]
        ordered = fuse(result['ids'][0], lexical_ids,k=retrieval_policy()['rrf_k'] if req.preprocessing_version=='parent-retrieval-v3' else 60,
                       dense_weight=retrieval_policy()['dense_weight'] if req.preprocessing_version=='parent-retrieval-v3' else .5) if req.mode == 'hybrid' else lexical_ids
        records = {record_id: {'text': doc, 'metadata': meta, 'distance': None}
            for record_id, doc, meta in zip(corpus['ids'], corpus['documents'], corpus['metadatas'])}
        for record_id, row in zip(result['ids'][0], rows):
            records[record_id] = row
        rows = [records[record_id] for record_id in ordered[:(20 if req.preprocessing_version=='parent-retrieval-v3' else req.top_k)]]
    if req.preprocessing_version=='parent-retrieval-v3':
        if req.rerank:
            rows = rerank_parents(req.query, rows, req.top_k)
        else:
            from parent_retrieval import restore_parents
            rows = restore_parents(rows, req.top_k)
    if req.contract_version:
        envelope = {'results': rows, 'tenant_id': req.tenant_id, **({} if req.rerank else {'rerank': False}), 'profile_id': req.profile_id,
                **{key: current[key] for key in ('generation', 'profile_version', 'snapshot',
                   'contract_version', 'embedding_model', 'preprocessing_version')},
                'mode': req.mode, 'rrf_k': (retrieval_policy()['rrf_k'] if req.preprocessing_version=='parent-retrieval-v3' else 60) if req.mode == 'hybrid' else None,
                'candidate_counts': {'dense': dense_count, 'lexical': lexical_count}}
        if cache_key:
            remember(cache_key, envelope)
        return envelope
    return {"results": rows}
