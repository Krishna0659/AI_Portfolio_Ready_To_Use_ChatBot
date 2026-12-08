import {z} from 'zod';
import {authorizedTransaction} from '../../../../packages/domain/authorization';
import {chat} from '../../../../packages/domain/rag';

export async function POST(request:Request, context:{params:Promise<{site:string}>}){
  const origin=request.headers.get('origin');
  const headers={'Cache-Control':'no-store','Vary':'Origin','Access-Control-Allow-Origin':origin??'null'};
  const reply=(error:string,status:number)=>Response.json({error},{status,headers});
  const parts=(await context.params).site.split('.');
  if(!origin || !z.tuple([z.uuid(),z.uuid(),z.uuid()]).safeParse(parts).success) return reply('Chat unavailable.',404);
  const [tenant,owner,id]=parts;
  const reader=request.body?.getReader();
  if(!reader)return reply('Enter a question.',400);
  const chunks:Uint8Array[]=[];
  let bytes=0;
  while(true){
    const {done,value}=await reader.read();
    if(done)break;
    bytes+=value.length;
    if(bytes>4000){await reader.cancel();return reply('Question too long.',413);}
    chunks.push(value);
  }
  const question=Buffer.concat(chunks).toString('utf8').trim();
  if(!question || question.length>1000)return reply('Enter a question of up to 1000 characters.',400);
  const filter=`tenant_id=$1 AND settings->'visitor'->>'id'=$2 AND settings->'visitor'->>'origin'=$3
    AND current_version::text=settings->'visitor'->>'version' AND settings->>'integration'='rag'`;
  try{
    const state=await authorizedTransaction(tenant,owner,true,async db=>{
      const row=(await db.query(`SELECT settings->'visitor' AS config FROM drafts WHERE ${filter} AND settings->'visitor'->>'owner'=$4 FOR UPDATE`,[tenant,id,origin,owner])).rows[0];
      if(!row)return null;
      if(Date.now()-Number(row.config.lastAsk??0)<10000)throw Object.assign(Error(),{status:429});
      await db.query("UPDATE drafts SET settings=jsonb_set(settings,'{visitor,lastAsk}',to_jsonb($2::bigint)) WHERE tenant_id=$1",[tenant,Date.now()]);
      return row.config;
    });
    if(!state)return reply('Chat unavailable.',404);
    const answer=await chat(tenant,state.owner,question);
    const current=await authorizedTransaction(tenant,owner,true,db=>db.query(`SELECT 1 FROM drafts WHERE ${filter} AND current_version=$4`,[tenant,id,origin,state.version]));
    if(!current.rowCount || (answer.status==='answered' && Number(answer.profile_version)!==state.number))return reply('Knowledge changed. Please try again.',409);
    return Response.json({answer:answer.answer,sources:(answer.citations??[]).map((item:{section:string})=>item.section)},{headers});
  }catch(error){
    const status=(error as {status?:number}).status;
    if(status===429)return reply('Please wait a few seconds before asking again.',429);
    return reply('Chat is temporarily unavailable. Please try again.',503);
  }
}
