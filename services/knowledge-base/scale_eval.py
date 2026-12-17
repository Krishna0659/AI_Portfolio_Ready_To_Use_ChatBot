"""Offline microbenchmark. Never imports the application or opens a provider."""
import hashlib, json, math, time, os
from concurrent.futures import ThreadPoolExecutor
from statistics import mean
import numpy as np
import psutil
import parent_retrieval as parent
from ranking import lexical, fuse, tokens

fixtures = ['Atlas stores invoices in Pune', 'Beacon retains logs for seven days',
            'Atlas uses PostgreSQL', 'Beacon uses SQLite', 'Payroll runs in Mumbai']
cases = [('Where are Atlas invoices stored?', {0}), ('Which database does Atlas use?', {2}),
         ('Beacon logs retention?', {1}), ('Atlas and Beacon databases?', {2,3}),
         ('Who won Wimbledon?', set()), ('Other tenant secret delta?', set())]
policy = parent.retrieval_policy()
now = time.perf_counter

def embed(text):
    vec = np.zeros(128)
    for word in tokens(text):
        for term in (['database'] if word in ['postgresql','sqlite','databases'] else [])+[word]:
            vec[hashlib.sha256(term.encode()).digest()[0]%128] += 1
    return vec / max(np.linalg.norm(vec),1)

class Double:
    def encode(self,pairs):
        return np.array([10*float(embed(q)@embed(doc))-10 for q,doc in pairs])

parent.reranker = Double

def percentiles(times):
    return np.round(np.percentile(times,[50,95,99]),3).tolist()

def bench(count,clients):
    start = now()
    docs = fixtures+[f'Archive entry {i} for shipping' for i in range(count-5)]
    matrix = np.stack(list(map(embed,docs)))
    build = now()-start
    def query(case):
        q, gold = case
        start = now()
        dense = [int(i) for i in np.argsort(-(matrix@embed(q)),kind='stable')[:20]]
        d = now()
        lex = lexical(q,docs)[:20]
        l = now()
        hybrid = fuse(dense,lex,policy['rrf_k'],policy['dense_weight'])[:20]
        h = now()
        rows = [dict(text=docs[i],metadata=dict(section='test',parent_record_id=i,parent_text=docs[i],row=i)) for i in hybrid]
        ranked = [r['metadata']['row'] for r in parent.rerank_parents(q,rows,3)]
        end = now()
        return [dense[:3],lex[:3],hybrid[:3],ranked],gold,[(d-start)*1000,(l-d)*1000,(h-start)*1000,(end-h)*1000,(end-start)*1000]
    start = now()
    with ThreadPoolExecutor(clients) as workers:
        results = list(workers.map(query,cases*20))
    out = dict(clients=clients,rows=count,build_rows_s=round(count/build),combined_qps=round(len(results)/(now()-start),1),
               ms=list(map(percentiles,zip(*(r[2] for r in results)))))
    for i,name in enumerate(['dense','lexical','hybrid','reranked']):
        scores, abstain = [],[]
        for rankings,gold,_ in results:
            ids = rankings[i]
            if not gold:
                abstain.append(not ids)
                continue
            hits = [rank for rank,x in enumerate(ids,1) if x in gold]
            dcg = lambda ranks: sum(1/math.log2(1+r) for r in ranks)
            scores.append((len(hits)/len(gold),1/hits[0] if hits else 0,dcg(hits)/dcg(range(1,len(gold)+1)),len(hits)/max(1,len(ids))))
        out[name] = [round(mean(col),4) for col in zip(*scores)]+[mean(abstain)]
    return out

if __name__ == '__main__':
    process = psutil.Process()
    print(json.dumps(dict(runs=[bench(1000,n) for n in (10,25,50,100)],
        cpu_s=time.process_time(),rss_bytes=process.memory_info().rss),indent=2))
