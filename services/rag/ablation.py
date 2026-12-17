"""CPU-only exact cosine benchmark. Never contacts a live tenant or provider."""
import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from enterprise_metrics import grade
from strategy import policy, STRATEGIES, classify

ROOT = Path(__file__).resolve().parent
KB = ROOT.parent/'knowledge-base'
sys.path.insert(0, str(KB))
from ranking import lexical, fuse, tokens

P = json.loads((KB/'retrieval_policy.json').read_text())
WEIGHTS = 'model_quint8_avx2.onnx'
HASHES = {
    'dense': ('sentence-transformers/all-MiniLM-L6-v2',
              'be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037',
              'b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21'),
    'cross': ('cross-encoder/ms-marco-MiniLM-L-6-v2',
              'd241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66',
              'c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9')}


class Network:
    def __init__(self, root, name):
        path = root/name
        repo, *hashes = HASHES[name]
        for file, sha in zip(['tokenizer.json', WEIGHTS], hashes):
            target = path/file
            if not target.exists():
                import requests
                path.mkdir(parents=True, exist_ok=True)
                url = 'onnx/'+file if file == WEIGHTS else file
                response = requests.get(f'https://huggingface.co/{repo}/resolve/main/{url}', timeout=120)
                response.raise_for_status()
                target.write_bytes(response.content)
            if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
                raise ValueError(f'checksum mismatch: {target}')
        self.tok = Tokenizer.from_file(str(path/'tokenizer.json'))
        self.tok.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(path/WEIGHTS), opts, providers=['CPUExecutionProvider'])

    def run(self, texts):
        enc = self.tok.encode_batch(texts)
        ids, mask, types = [np.array([getattr(x, k) for x in enc], dtype=np.int64)
                            for k in ('ids', 'attention_mask', 'type_ids')]
        y = self.session.run(None, dict(input_ids=ids, attention_mask=mask, token_type_ids=types))[0]
        if y.ndim == 2:
            return y.ravel()
        vectors = (y*mask[:, :, None]).sum(axis=1)
        return vectors/np.linalg.norm(vectors, axis=1, keepdims=True)


def index(docs, model, size, overlap):
    ids, chunks = [], []
    for key, text in docs.items():
        offsets = model.tok.encode(text, add_special_tokens=False).offsets
        for a in range(0, len(offsets), size-overlap):
            b = min(len(offsets), a+size)
            ids.append(key)
            chunks.append(key.split('.')[1]+' '+text[offsets[a][0]:offsets[b-1][1]])
            if b == len(offsets):
                break
    return ids, chunks, model.run(['Profile: Enterprise\nSection: '+s for s in chunks])


def search(q, name, k, corpus, docs, dense, cross):
    q, mode, limit, rerank = policy(name, q, k)
    ids, chunks, matrix = corpus
    d = [] if mode == 'lexical' else np.argsort(-(matrix @ dense.run([q])[0]), kind='stable')[:20].tolist()
    lex = [] if mode == 'dense' else lexical(q, chunks)[:20]
    ranks = fuse(d, lex, P['rrf_k'], P['dense_weight']) if mode == 'hybrid' else d or lex
    keys = list(dict.fromkeys(ids[i] for i in ranks[:20]))
    if rerank and keys:
        scores = cross.run([(q, 'Profile: Enterprise\nSection: '+i.split('.')[1]+'\n'+docs[i]) for i in keys])
        order = np.argsort(-scores, kind='stable')
        weight, base = P['reranker_weight'], P['rank_fusion_k']+1
        mixed = (1-weight)/(base+np.arange(len(keys))) + weight/(base+np.argsort(order))
        keys = [keys[i] for i in np.argsort(-mixed, kind='stable') if scores[i]>=P['cross_encoder_threshold']]
    return keys[:limit]


def generate(q, keys, docs):
    # Independent deterministic extractive control. No labels available to this function.
    kind = classify(q)
    if kind in ('unsupported', 'ambiguous') or not keys:
        return [], []
    terms = set(tokens(q))
    selected = [i for i in keys if terms.intersection(tokens(docs[i]))][:2 if kind in ('comparison','hop') else 1]
    return [docs[i] for i in selected], selected


def run(args):
    fixture = json.loads((ROOT/'fixtures/enterprise.json').read_text(encoding='utf8'))
    docs = fixture['documents']
    dense, cross = [Network(args.models, name) for name in HASHES]
    results = []
    for size, overlap, k, split, methods in [
            (48,12,5,'dev',STRATEGIES), (24,6,5,'dev',['reranked']),
            (48,0,5,'dev',['reranked']), (48,12,3,'dev',['reranked']),
            (48,12,5,'held',STRATEGIES)]:
        corpus = index(docs, dense, size, overlap)
        for method in methods:
            values = defaultdict(list)
            for case in fixture['cases']:
                if case['split'] != split:
                    continue
                q = case['query']
                start = perf_counter()
                keys = search(q, method, k, corpus, docs, dense, cross)
                values['retrieval_ms'].append((perf_counter()-start)*1000)
                claims, cites = generate(q, keys, docs)
                values['response_ms'].append((perf_counter()-start)*1000)
                values['context_wordpieces'].append(sum(len(dense.tok.encode(docs[i]).ids) for i in keys))
                for field, v in grade(case, keys, claims, cites, docs, k).items():
                    values[field].append(v)
            row = dict(split=split, strategy=method, size=size, overlap=overlap, k=k,
                       n=len(values['response_ms']), qps=round(1000/mean(values['response_ms']), 3))
            for field, series in values.items():
                row[field] = round(mean(series), 5)
                if field.endswith('_ms'):
                    for p in (50,95):
                        row[field+str(p)] = round(float(np.percentile(series,p)),3)
            print(split, method, row['recall'], row['response_ms95'], flush=True)
            results.append(row)
            args.output.write_text(json.dumps(results, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('models', type=Path)
    parser.add_argument('output', type=Path)
    run(parser.parse_args())
