"""Synthetic partition scaling, independent of Chroma or network. Run with OPENBLAS_NUM_THREADS=1."""
from concurrent.futures import ThreadPoolExecutor
import time, json
import psutil
import numpy as np
from scale_eval import embed, lexical, fuse, fixtures, percentiles

clock = time.perf_counter

def drill(tenants, chunks):
    rows = chunks//tenants
    docs = {}
    start = clock()
    for t in range(tenants):
        texts = [f'tenant{t} {x}' for x in fixtures]+[f'tenant{t} order {i}' for i in range(rows-5)]
        docs[t] = (texts,np.stack([embed(x) for x in texts]))
    build = clock()-start
    def request(i):
        t = i%tenants
        texts, matrix = docs[t]
        q = 'Atlas invoices'
        start = clock()
        d = np.argsort(-(matrix@embed(q)),kind='stable')[:20]
        ids = fuse(d,lexical(q,texts)[:20],60,.75)[:3]
        assert all(texts[k].startswith(f'tenant{t} ') for k in ids)
        return (clock()-start)*1000, int(0 in ids)
    runs = []
    for clients in (10,25,50,100):
        start = clock()
        with ThreadPoolExecutor(clients) as pool:
            samples = list(pool.map(request,range(max(200,tenants))))
        elapsed = clock()-start
        runs.append(dict(clients=clients,requests=len(samples),qps=round(len(samples)/elapsed,1),
                         ms=percentiles([x for x,_ in samples]),hits=sum(h for _,h in samples)))
    return dict(tenants=tenants,chunks=chunks,build_s=round(build,3),
                rss_bytes=psutil.Process().memory_info().rss,runs=runs)

if __name__=='__main__':
    print(json.dumps([drill(*x) for x in [(10,1000),(100,10000),(500,100000)]],indent=2))
