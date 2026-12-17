"""Run from repository root with PostgreSQL 16 binaries on PATH and psycopg2."""
import contextlib, json, pathlib, secrets, socket, subprocess, tempfile, time
from concurrent.futures import ThreadPoolExecutor
import psycopg2

clock = time.perf_counter
root = pathlib.Path
run = subprocess.check_call

@contextlib.contextmanager
def cluster(folder):
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = str(s.getsockname()[1])
    password = secrets.token_hex(24)
    pw = folder.with_suffix('.password')
    pw.write_text(password)
    run(['initdb','-D',folder,'-U','bench','-A','scram-sha-256','--pwfile',pw,'-E','UTF8','--locale=C'],timeout=900,stdout=subprocess.DEVNULL)
    args = ['pg_ctl','-D',folder,'-w']
    run(args+['-l',folder/'log','-o',f'-p {port} -h 127.0.0.1 -c shared_buffers=32MB','start'],stdout=subprocess.DEVNULL)
    try:
        yield dict(host='127.0.0.1', port=port, user='bench', password=password, dbname='postgres')
    finally:
        run(args+['stop','-m','fast'],stdout=subprocess.DEVNULL)

def connect(config):
    db = psycopg2.connect(**config)
    db.autocommit = True
    return db

def one(c, sql, args=()):
    c.execute(sql,args)
    return c.fetchone()[0]

def main(tmp):
    result = {}
    with cluster(tmp/'source') as conf, contextlib.closing(connect(conf)) as db:
        c = db.cursor()
        c.execute('create role portfolio_worker')
        for f in ['schema','worker']:
            c.execute(root(f'packages/db/{f}.sql').read_text(encoding='utf8'))
        import sys
        baseline = '--compare-local-baseline' in sys.argv
        if baseline:
            c.execute(root('baseline.sql').read_text(encoding='utf8'))
        for phase in (['before','after'] if baseline else ['after']):
          if phase=='after':
            c.execute(root('packages/db/worker.sql').read_text(encoding='utf8'))
          for tenants, workers in [(10,1),(10,2),(10,4),(100,4),(500,4)]:
            c.execute('truncate accounts cascade')
            c.execute("""insert into accounts select gen_random_uuid(),'test',i::text,'synthetic' from generate_series(1,%s)i;
              insert into workspaces(id,owner_id) select id,id from accounts;
              insert into sources(id,tenant_id,kind,label,locator) select gen_random_uuid(),id,'upload','test','test.txt' from accounts,generate_series(1,%s);
              insert into jobs(id,tenant_id,source_id) select gen_random_uuid(),tenant_id,id from sources""",(tenants,max(1,100//tenants)))
            ids = [r[0] for r in (c.execute('select worker_tenants()') or c.fetchall())]
            def consume(offset):
                waits = []
                with contextlib.closing(connect(conf)) as conn:
                    cur = conn.cursor()
                    cur.execute('set role portfolio_worker')
                    while True:
                        count = len(waits)
                        for tenant in ids[offset:]+ids[:offset]:
                            job = one(cur,'select worker_claim(%s,false)',(tenant,))
                            if not job:
                                continue
                            waits.append(one(cur,'select extract(epoch from clock_timestamp()-%s::timestamptz)::float*1000',(job['created_at'],)))
                            time.sleep(.005)
                            args = (tenant,job['id'],job['lease'],'approved only after review','a'*64)
                            sql = 'select worker_complete(%s,%s,%s,%s,%s)'
                            assert one(cur,sql,args)
                            assert not one(cur,sql,args)
                        if count == len(waits):
                            return waits
            start = clock()
            with ThreadPoolExecutor(workers) as pool:
                waits = sorted(sum(pool.map(consume,range(workers)),[]))
            elapsed = clock()-start
            assert len(waits)==one(c,'select count(*) from snapshots')==max(100,tenants)
            result[f'{phase}_{tenants}t_{workers}w'] = dict(jobs=len(waits),jobs_s=round(len(waits)/elapsed,2),claim_age_p95_ms=round(waits[int(.95*len(waits))-1],2))
            print(json.dumps(result),flush=True,file=sys.stderr)
        c.execute('delete from sources where tenant_id=%s',(ids[0],))
        dump = tmp/'db.dump'
        import os
        def transfer(binary, cfg, options):
            run([binary,'-h',cfg['host'],'-p',cfg['port'],'-U','bench',*options],env=dict(os.environ,PGPASSWORD=cfg['password']))
        start = clock()
        transfer('pg_dump',conf,['-Fc','-f',dump,'postgres'])
        result['dump_s'] = round(clock()-start,3)
        result['bytes'] = dump.stat().st_size
        start = clock()
        c.execute('create database isolated_restore template template0')
        with contextlib.closing(connect(dict(conf,dbname='isolated_restore'))) as restored:
            cur = restored.cursor()
            transfer('pg_restore',conf,['-e','-d','isolated_restore',dump])
            assert one(cur,'select count(*) from snapshots')==499
            assert not one(cur,'select count(*) from sources where tenant_id=%s',(ids[0],))
            result['fresh_database_and_restore_s'] = round(clock()-start,3)
    print(json.dumps(result,indent=2))

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()) as folder:
        main(root(folder))
