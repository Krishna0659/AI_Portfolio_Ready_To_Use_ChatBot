import {timingSafeEqual} from 'node:crypto';
import {pool,identityPool,workerPool} from '../../../../packages/db';

export const runtime='nodejs';
async function checkKnowledge(){
 const base=process.env.RAG_KB_URL,key=process.env.KB_PROBE_KEY;
 if(!base||!key)return false;
 const response=await fetch(new URL('/health/probe',base),{
  headers:{'X-Probe-Key':key},redirect:'error',cache:'no-store',signal:AbortSignal.timeout(3000)
 });
 return response.ok && (await response.json()).status==='ready';
}
export async function GET(request:Request){
 const secret=process.env.OPS_TOKEN;
 const actual=Buffer.from(request.headers.get('authorization')??'');
 const expected=Buffer.from('Bearer '+secret);
 if(!secret||secret.length<32||actual.length!==expected.length||!timingSafeEqual(actual,expected))
  return new Response(null,{status:404});
 const [stats,knowledgeAndChroma]=await Promise.all([
  workerPool.query('SELECT worker_stats() AS stats').then(r=>r.rows[0].stats).catch(()=>null),
  checkKnowledge().catch(()=>false)
 ]);
 const pools=Object.fromEntries(Object.entries({web:pool,identity:identityPool,worker:workerPool})
  .map(([name,p])=>[name,{total:p.totalCount,idle:p.idleCount,waiting:p.waitingCount}]));
 const ready=!!stats && stats.workers>0 && knowledgeAndChroma;
 return Response.json({ready,postgres:!!stats,knowledgeAndChroma,stats,pools,
  rssBytes:process.memoryUsage().rss,cpuMicros:process.cpuUsage()},
  {status:ready?200:503,headers:{'Cache-Control':'no-store'}});
}
