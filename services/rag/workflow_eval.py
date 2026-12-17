"""Exercise scoped retrieval, prompt budgeting, generation and verification on synthetic snapshots."""
import argparse
from collections import defaultdict
import hashlib
import json
from observability import metrics as telemetry
from pathlib import Path
from statistics import mean
from time import perf_counter

from ablation import ROOT, Network, index, search, grade, np, generate
from agent import respond
from evaluation import synthetic_documents
from generation import answer
from gemini import GeminiClient, MODEL
from retrieval import RetrievalScope
from staging import cached, remember, clear_profile
from indexing import CONTRACT, PREPROCESSING


class SyntheticKB:
    def __init__(self, docs, models):
        self.docs = docs
        self.models = models
        self.corpus = index(docs, models[0], 48, 12)
        self.scope = RetrievalScope('rag-evaluation','synthetic-v1',1,1,'onnx',hashlib.sha256(
            json.dumps(docs).encode()).hexdigest())
        items = [dict(id=k.replace('.','_'), section=k.split('.')[1],text=v) for k,v in docs.items()]
        documents, _ = synthetic_documents(dict(data_classification='synthetic',version='1',documents=items),'onnx')
        self.rows = {}
        self.labels = {}
        for k, doc in zip(docs,documents):
            row = doc['chunks'][0]
            row['metadata'].update(snapshot=self.scope.snapshot, profile_version=1, contract_version=CONTRACT,
                                   preprocessing_version=PREPROCESSING, source_type=k.split('.')[1])
            self.rows[k] = row
            self.labels[row['metadata']['chunk_id']] = k
        self.trace = []
        self.hits = []

    def _request(self, path, payload, **kwargs):
        req = json.loads(payload)
        assert path=='/v1/query' and all(req[k]==v for k,v in vars(self.scope).items())
        q, mode, k = [req.pop(key) for key in ('query','mode','top_k')]
        method = 'reranked' if req.pop('rerank',True) else mode
        cache_key = (self.scope.tenant_id,self.scope.profile_id,'results',hashlib.sha256(payload).digest())
        keys = cached(cache_key)
        self.hits.append(keys is not None)
        if keys is None:
            keys = search(q,method,k,self.corpus,self.docs,*self.models)
            remember(cache_key,keys)
        self.trace.extend(keys)
        return 200, dict(**req, rerank=method=='reranked', mode=mode,rrf_k=60 if mode=='hybrid' else None,
                         candidate_counts=dict(dense=0,lexical=0), results=[self.rows[i] for i in keys])


class Control:
    """Synthetic selector. Simulated usage is deliberately excluded from billing metrics."""
    model = MODEL

    def limits(self, deadline):
        return 32768, 8192

    def count(self, request, deadline):
        return len(json.dumps(request))

    def generate(self, request, deadline):
        data = json.loads(request['contents'][0]['parts'][0]['text'])
        docs = {e['evidence_id']:e['text'] for e in data['evidence']}
        _, ids = generate(data['question'],list(docs),docs)
        output = dict(status='answered' if ids else 'insufficient_evidence',
                      claims=[dict(evidence_id=i) for i in ids])
        count = self.count(request,deadline)
        return dict(modelVersion=self.model,usageMetadata=dict(promptTokenCount=count,
                    candidatesTokenCount=1,totalTokenCount=count+1),
                    candidates=[dict(finishReason='STOP',content=dict(role='model',parts=[dict(text=json.dumps(output))]))])


def run(args):
    fixture = json.loads((ROOT/'fixtures/enterprise.json').read_text(encoding='utf8'))
    kb = SyntheticKB(fixture['documents'], [Network(args.models,n) for n in ('dense','cross')])
    provider = GeminiClient() if args.gemini else Control()
    reports = []
    for fn in (answer, respond):
        values = defaultdict(list)
        cases = []
        clear_profile(kb.scope.tenant_id,kb.scope.profile_id)
        kb.hits.clear()
        for c in fixture['cases']:
            if c['split'] != args.split:
                continue
            kb.trace.clear()
            before = telemetry.snapshot()['token_totals']
            start = perf_counter()
            result = fn(kb,provider,kb.scope,c['query'])
            elapsed = (perf_counter()-start)*1000
            if result['status'] not in ('answered','insufficient_evidence'):
                raise RuntimeError(result['status'])
            claims = result['answer'].split('\n\n') if result['grounded'] else []
            cites = [kb.labels[row['chunk_id']] for row in result['citations']]
            metrics = grade(c,kb.trace,claims,cites,kb.docs,5)
            for field in ('correct','citation_precision','citation_recall','faithfulness','unsupported',
                          'relevance','unknown_abstention','attack_abstention'):
                if field in metrics:
                    values[field].append(metrics[field])
            if args.gemini:
                after = telemetry.snapshot()['token_totals']
                for field in ('actual_input_tokens','actual_output_tokens','estimated_usd'):
                    if field in after or field != 'estimated_usd':
                        values[field].append(after.get(field,0)-before.get(field,0))
            values['response_ms'].append(elapsed)
            cases.append(dict(id=c['id'],status=result['status'],sources=cites))
        summary = {field:round(mean(series),5) for field,series in values.items()}
        summary.update(p50=float(np.percentile(values['response_ms'],50)),p95=float(np.percentile(values['response_ms'],95)),
                       cache_hits=sum(kb.hits),requests=len(kb.hits),qps=1000/mean(values['response_ms']))
        print(fn.__name__,summary,flush=True)
        reports.append(dict(workflow=fn.__name__,split=args.split,provider=provider.model if args.gemini else 'control',
                            summary=summary,cases=cases))
    args.output.write_text(json.dumps(reports,indent=2)+'\n')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('models',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--split',choices=['dev','held'],default='held')
    parser.add_argument('--gemini',action='store_true',help='Explicit opt-in to billable provider calls')
    run(parser.parse_args())
