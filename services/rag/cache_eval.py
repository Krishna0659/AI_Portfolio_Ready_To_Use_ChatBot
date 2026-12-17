"""Replay synthetic inputs, including one changed document and an exact query repeat."""
import json
import os
import sys
from pathlib import Path
from time import perf_counter

from ablation import ROOT, Network
from workflow_eval import SyntheticKB
from retrieval import experiment
from staging import vectors_for


class Encoder:
    def __init__(self, net):
        self.net = net
        self.count = 0

    def encode(self, texts, **kwargs):
        self.count += len(texts)
        return self.net.run(texts)


def main(root, output):
    os.environ['KB_CACHE'] = '1'
    fixture = json.loads((ROOT/'fixtures/enterprise.json').read_text(encoding='utf8'))
    docs = fixture['documents']
    kb = SyntheticKB(docs, [Network(root,n) for n in ('dense','cross')])
    model = Encoder(kb.models[0])
    inputs = list(docs.values())
    results = {}
    for label in ('cold','changed'):
        if label=='changed':
            inputs[0] += ' Updated.'
        prior = model.count
        start = perf_counter()
        vectors_for(model, inputs, next(iter(kb.rows.values()))['metadata'])
        results[label] = dict(encoded=model.count-prior,total=len(inputs),ms=(perf_counter()-start)*1000)
    queries = [c['query'] for c in fixture['cases'] if c['split']=='dev']
    for label in ('first','replay'):
        kb.hits.clear()
        start = perf_counter()
        rows = [experiment(kb,kb.scope,q,'hybrid')['results'] for q in queries]
        results[label] = dict(hits=sum(kb.hits),total=len(kb.hits),ms=(perf_counter()-start)*1000)
        if label=='first':
            original = rows
        else:
            assert original==rows
    output.write_text(json.dumps(results,indent=2)+'\n')
    print(results)


if __name__=='__main__':
    main(Path(sys.argv[1]),Path(sys.argv[2]))
