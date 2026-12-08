import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {POST} from '../app/api/visitor/[site]/route';
import {pool} from '../packages/db';
import {fixturePool} from './fixture-db';

after(()=>Promise.all([pool.end(),fixturePool.end()]));
test('public questions require the enabled origin and exact version, and share a database-backed limit',async()=>{
  const tenant=randomUUID(),owner=randomUUID(),version=randomUUID(),id=randomUUID();
  const origin='https://hotel.example';
  const ask=(from=origin)=>POST(new Request('http://localhost/chat',{method:'POST',headers:{origin:from},body:'When is check-in?'}),{params:Promise.resolve({site:[tenant,owner,id].join('.')})});
  try{
    await fixturePool.query("INSERT INTO accounts(id,issuer,subject,name) VALUES($1::uuid,'visitor-test',$1::text,'Hotel')",[owner]);
    await fixturePool.query('INSERT INTO workspaces(id,owner_id) VALUES($1,$2)',[tenant,owner]);
    await fixturePool.query("INSERT INTO drafts(tenant_id,content,current_version,settings) VALUES($1,'{}',$2,$3)",[tenant,version,{integration:'rag',visitor:{id,version,owner,origin,number:1,lastAsk:Date.now()}}]);
    assert.equal((await ask('https://elsewhere.example')).status,404);
    assert.equal((await ask()).status,429);
    await fixturePool.query("UPDATE drafts SET current_version=NULL WHERE tenant_id=$1",[tenant]);
    assert.equal((await ask()).status,404);
    await fixturePool.query("UPDATE drafts SET current_version=$2,settings=settings-'visitor' WHERE tenant_id=$1",[tenant,version]);
    assert.equal((await ask()).status,404);
  }finally{
    await fixturePool.query('DELETE FROM workspaces WHERE id=$1',[tenant]);
    await fixturePool.query('DELETE FROM accounts WHERE id=$1',[owner]);
  }
});
