import {chat,ragConfigured} from '../../../../packages/domain/rag';
import {NextResponse} from 'next/server';
import {randomUUID} from 'node:crypto';
import {mkdir,writeFile,unlink} from 'node:fs/promises';
import {z} from 'zod';
import {cookies} from 'next/headers';
import {eraseAccount,queueErasure,recentSession} from '../../../../packages/domain/lifecycle';
import {session,mutation,cookieName} from '../../../../packages/domain/auth';
import {authorizedTransaction} from '../../../../packages/domain/authorization';
import {profileSchema,emptyProfile,hash,markdown,Profile} from '../../../../packages/contracts/profile';
import {safeUrl,githubReadme} from '../../../../services/fetch-broker/fetch';
import {defaultFileStore} from '../../../../packages/domain/filestore';
import {validateUpload} from '../../../../packages/domain/upload-validator';
export const runtime='nodejs';
const fail=(message:string,status=400)=>{throw Object.assign(Error(message),{status});};
async function body(req:Request){const reader=req.body?.getReader();if(!reader)return {};let size=0;const chunks=[];while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>1048576){await reader.cancel();fail('Request too large',413);}chunks.push(value);}return JSON.parse(Buffer.concat(chunks).toString());}
type Context={params:Promise<{path:string[]}>};
async function handler(req:Request,ctx:Context){try{const s=await session();if(!s)return NextResponse.json({error:'Sign in to continue'},{status:401});const route=(await ctx.params).path.join('/'),tenant=s.tenant_id;
 if(req.method!=='GET')mutation(req,s);
 if(req.method==='GET')return await authorizedTransaction(tenant,s.user_id,req.method!=='GET',async db=>{
 if(route==='workspace'){const draft=(await db.query('SELECT * FROM drafts')).rows[0];const sources=(await db.query('SELECT s.*, (SELECT row_to_json(j) FROM jobs j WHERE j.source_id=s.id ORDER BY created_at DESC LIMIT 1) job FROM sources s ORDER BY consented_at DESC')).rows;const snapshots=(await db.query('SELECT * FROM snapshots ORDER BY created_at DESC')).rows;const versions=(await db.query('SELECT * FROM versions ORDER BY number DESC')).rows;const events=(await db.query('SELECT * FROM events ORDER BY generation DESC')).rows;const audit=(await db.query('SELECT * FROM audit ORDER BY created_at DESC LIMIT 30')).rows;
  // Phase 4: compute KB delivery status for the UI from the latest non-superseded event
  const latestEvent=events.find((e:Record<string,unknown>)=>e.status!=='superseded')??null;
  const kbDelivery={status:latestEvent?.status??'not_configured',generation:latestEvent?.generation??0,mode:latestEvent?.mode??null};
  return NextResponse.json({csrf:s.csrf,name:s.name,draft,sources,snapshots,versions,events,audit,kbDelivery,local:s.issuer==='local-development'});}
 const exportMatch=route.match(/^versions\/([\w-]+)\/export$/);if(exportMatch){const versionId=z.uuid().parse(exportMatch[1]);const version=(await db.query('SELECT * FROM versions WHERE id=$1',[versionId])).rows[0];if(!version)fail('Version not found',404);const format=new URL(req.url).searchParams.get('format')==='markdown'?'markdown':'json';await db.query('INSERT INTO exports(id,tenant_id,version_id,format,requested_by) VALUES($1,$2,$3,$4,$5)',[randomUUID(),tenant,versionId,format,s.user_id]);await db.query('INSERT INTO audit(id,tenant_id,action) VALUES($1,$2,$3)',[randomUUID(),tenant,`Exported version ${version.number} as ${format}`]);const isMd=format==='markdown';return new Response(isMd?version.markdown:JSON.stringify(version.content,null,2),{headers:{'Content-Type':isMd?'text/markdown; charset=utf-8':'application/json','Content-Disposition':`attachment; filename="profile-v${version.number}.${isMd?'md':'json'}"`,'Cache-Control':'no-store'}});}
 return NextResponse.json({error:'Not found'},{status:404});});
 if(route==='upload'){
 if(Number(req.headers.get('content-length'))>11*1024*1024)fail('Upload exceeds 10 MB',413);
 // Bound the full multipart body before parsing; content-length alone is untrusted.
 const reader=req.body!.getReader();let size=0;const chunks=[];while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>11*1024*1024){await reader.cancel();fail('Upload exceeds 10 MB',413);}chunks.push(value);}
 const form=await new Response(Buffer.concat(chunks),{headers:{'Content-Type':req.headers.get('content-type')??''}}).formData();const file=form.get('file');if(!(file instanceof File)||form.get('consent')!=='true')fail('Choose a file and confirm import consent');
 const upload=file as File;const ext=upload.name.split('.').pop()?.toLowerCase();
 const buffer=Buffer.from(await upload.arrayBuffer());
 const validated=validateUpload(buffer,ext??'');
 const locator=`${randomUUID()}.${validated.ext}`,id=randomUUID();
 await defaultFileStore.putImmutable(locator,buffer);
 try{await authorizedTransaction(tenant,s.user_id,req.method!=='GET',async db=>{await db.query('SELECT tenant_id FROM drafts FOR UPDATE');const count=Number((await db.query('SELECT count(*) FROM sources')).rows[0].count);if(count>=10)fail('Maximum 10 sources per workspace');await db.query('INSERT INTO sources(id,tenant_id,kind,label,locator) VALUES($1,$2,\'upload\',$3,$4)',[id,tenant,upload.name.slice(0,200),locator]);await db.query('INSERT INTO jobs(id,tenant_id,source_id) VALUES($1,$2,$3)',[randomUUID(),tenant,id]);});}catch(e){await defaultFileStore.delete(locator).catch(()=>{});throw e;}return NextResponse.json({id});}
 const data=await body(req);
 if(route==='chat'){const input=z.object({question:z.string().trim().min(1).max(1000)}).strict().parse(data);return NextResponse.json(await chat(tenant,s.user_id,input.question),{headers:{'Cache-Control':'no-store'}});}
 if(route==='account/erase'){z.object({confirm:z.literal('DELETE MY ACCOUNT')}).strict().parse(data);const result=await eraseAccount(tenant,s.user_id,s.token_hash);(await cookies()).delete(cookieName);return NextResponse.json(result,{status:202});}
 return await authorizedTransaction(tenant,s.user_id,req.method!=='GET',async db=>{
 const draft=(await db.query('SELECT * FROM drafts FOR UPDATE')).rows[0];if(!draft)fail('Workspace unavailable',404);
 const audit=async(action:string)=>db.query('INSERT INTO audit(id,tenant_id,action) VALUES($1,$2,$3)',[randomUUID(),tenant,action]);
 if(route==='sources'){
 const input=z.object({kind:z.enum(['web','github']),url:z.string().max(2048),consent:z.literal(true)}).strict().parse(data);const url=safeUrl(input.url);if(input.kind==='github')githubReadme(input.url);const existing=(await db.query("SELECT s.id,j.status FROM sources s LEFT JOIN LATERAL (SELECT status FROM jobs WHERE source_id=s.id ORDER BY created_at DESC LIMIT 1) j ON true WHERE s.locator=$1 AND s.kind=$2 AND s.status='active'",[url.href,input.kind])).rows[0];
 if(existing){let message='This source is already connected. Select it below to inspect its evidence.';if(existing.status==='failed'||existing.status==='cancelled'){await db.query('INSERT INTO jobs(id,tenant_id,source_id) VALUES($1,$2,$3)',[randomUUID(),tenant,existing.id]);message='Existing source found. Its failed import has been queued for retry.';}else if(['queued','running'].includes(existing.status))message='This source is already queued or importing. Its status is shown below.';return NextResponse.json({id:existing.id,existing:true,message});}
 const count=Number((await db.query('SELECT count(*) FROM sources')).rows[0].count);if(count>=10)fail('Maximum 10 sources per workspace');
 const id=randomUUID();await db.query('INSERT INTO sources(id,tenant_id,kind,label,locator) VALUES($1,$2,$3,$4,$5)',[id,tenant,input.kind,input.kind==='github'?url.pathname.slice(1):url.hostname,url.href]);await db.query('INSERT INTO jobs(id,tenant_id,source_id) VALUES($1,$2,$3)',[randomUUID(),tenant,id]);await audit('Source import requested');
 return NextResponse.json({id},{headers:{'X-RateLimit-Limit-Sources':'10','X-RateLimit-Remaining-Sources':String(Math.max(0,10-count-1))}});}
 if(route==='draft'){
 const input=z.object({revision:z.number().int(),content:profileSchema}).strict().parse(data);if(input.revision!==draft.revision)fail('This draft changed. Refresh before saving.',409);
 for(const f of input.content.sections.flatMap(section=>section.facts)){if(f.snapshotId){const evidence=await db.query('SELECT id FROM snapshots WHERE id=$1 AND source_id=$2',[f.snapshotId,f.sourceId]);if(!evidence.rowCount)fail('A source reference is unavailable');}}
 await db.query('UPDATE drafts SET content=$1,revision=revision+1 WHERE tenant_id=$2',[input.content,tenant]);await audit('Draft saved');return NextResponse.json({ok:true});}
  if(route==='draft/reject'||route==='reject'){
  const input=z.object({revision:z.number().int(),reason:z.string().max(500).optional()}).strict().parse(data);if(input.revision!==draft.revision)fail('Draft changed; refresh before rejecting',409);
  let resetContent=emptyProfile;if(draft.current_version){const curr=(await db.query('SELECT content FROM versions WHERE id=$1',[draft.current_version])).rows[0];if(curr)resetContent=curr.content;}
  await db.query('UPDATE drafts SET content=$1,revision=revision+1 WHERE tenant_id=$2',[resetContent,tenant]);await audit(input.reason?('Draft rejected: '+input.reason):'Draft rejected and reset to baseline');return NextResponse.json({ok:true});}
 if(route==='approve'){
 const input=z.object({revision:z.number().int(),reviewed:z.literal(true),publish:z.boolean(),partialAcknowledged:z.boolean()}).strict().parse(data);const key=z.string().min(8).max(128).parse(req.headers.get('idempotency-key'));const prior=(await db.query('SELECT * FROM idempotency WHERE key=$1',[key])).rows[0];if(prior){if(prior.request_hash!==hash(input))fail('Idempotency key was reused',409);return NextResponse.json(prior.response);}
 if(input.revision!==draft.revision)fail('Draft changed; review the current revision',409);const content=profileSchema.parse(draft.content);if(!content.displayName||!content.sections.some(s=>s.facts.length))fail('Add a name and at least one fact before approval');const pending=await db.query("SELECT s.id FROM sources s JOIN LATERAL (SELECT status FROM jobs WHERE source_id=s.id ORDER BY created_at DESC LIMIT 1) j ON true WHERE s.status='active' AND j.status IN ('queued','running','failed')");if(pending.rowCount&&!input.partialAcknowledged)fail('Acknowledge incomplete imports before approval');
 const id=randomUUID(),number=Number((await db.query('UPDATE drafts SET version_sequence=greatest(version_sequence,(SELECT coalesce(max(number),0) FROM versions))+1 RETURNING version_sequence number')).rows[0].number),h=hash(content);await db.query('INSERT INTO versions(id,tenant_id,number,content,content_hash,markdown,draft_revision,base_version_id) VALUES($1,$2,$3,$4,$5,$6,$7,$8)',[id,tenant,number,content,h,markdown(content),draft.revision,draft.current_version]);await db.query('INSERT INTO approvals(tenant_id,version_id,draft_revision,content_hash,actor_id,partial_ack,publish_consent) VALUES($1,$2,$3,$4,$5,$6,$7)',[tenant,id,draft.revision,h,s.user_id,input.partialAcknowledged,input.publish]);
  for(const section of content.sections){for(const f of section.facts){if(f.sourceId&&f.snapshotId){await db.query('INSERT INTO version_evidence(tenant_id,version_id,fact_id,snapshot_id,source_id) VALUES($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING',[tenant,id,f.id,f.snapshotId,f.sourceId]);}}}await db.query('UPDATE drafts SET current_version=$1,revision=revision+1 WHERE tenant_id=$2',[id,tenant]);
 if(input.publish){const mode=draft.settings.integration;await db.query('UPDATE drafts SET generation=generation+1 WHERE tenant_id=$1',[tenant]);await db.query("UPDATE events SET status='superseded' WHERE status='pending'");await db.query('INSERT INTO events(id,tenant_id,version_id,generation,mode,status) VALUES($1,$2,$3,$4,$5,$6)',[randomUUID(),tenant,id,draft.generation+1,mode,mode==='mock'||mode==='rag'?'pending':'blocked_configuration']);}
 await audit(`Approved version ${number}`);const response={id,number};await db.query('INSERT INTO idempotency(tenant_id,key,request_hash,response) VALUES($1,$2,$3,$4)',[tenant,key,hash(input),response]);return NextResponse.json(response);}
 if(route==='restore'){const id=z.uuid().parse(data.id);const version=(await db.query('SELECT number,content FROM versions WHERE id=$1',[id])).rows[0];if(!version)fail('Version not found',404);await db.query('UPDATE drafts SET content=$1,revision=revision+1 WHERE tenant_id=$2',[version.content,tenant]);await audit('Restored version '+version.number+' to draft for review');return NextResponse.json({ok:true});}
 if(route==='visitor'){
  const input=z.discriminatedUnion('enabled',[z.object({enabled:z.literal(false)}),z.object({enabled:z.literal(true),origin:z.url(),version:z.uuid()})]).parse(data);
  if(!input.enabled){await db.query("UPDATE drafts SET settings=settings-'visitor' WHERE tenant_id=$1",[tenant]);await audit('Visitor chat disabled');return NextResponse.json({ok:true});}
  const url=new URL(input.origin);
  if(url.protocol!=='https:'||url.username||url.password||url.pathname!=='/'||url.search||url.hash)fail('Enter the HTTPS origin of your website.');
  const synced=await db.query("SELECT v.number FROM kb_sync k JOIN versions v ON v.id=k.version_id WHERE k.tenant_id=$1 AND k.generation=$2 AND k.version_id=$3 AND k.status='succeeded' AND k.operation='publish'",[tenant,draft.generation,input.version]);
  if(draft.settings.integration!=='rag'||draft.current_version!==input.version||!synced.rowCount)fail('Publish and synchronize this version first.',409);
  const visitor={id:draft.settings.visitor?.id??randomUUID(),origin:url.origin,version:input.version,owner:s.user_id,number:Number(synced.rows[0].number)};
  await db.query("UPDATE drafts SET settings=jsonb_set(settings,'{visitor}',$1::jsonb) WHERE tenant_id=$2",[JSON.stringify(visitor),tenant]);
  await audit('Enabled visitor chat for approved version '+visitor.number);
  return NextResponse.json({ok:true});
 }
 if(route==='settings'){const settings=z.object({theme:z.enum(['light','dark','system']),greeting:z.string().max(200),position:z.enum(['bottom_left','bottom_right']),integration:z.enum(['disabled','mock','rag'])}).strict().parse(data);if(settings.integration==='rag'&&!ragConfigured())fail('Configure the knowledge service before enabling chat.',503);await db.query('UPDATE drafts SET settings=settings || $1::jsonb WHERE tenant_id=$2',[settings,tenant]);await audit('Settings updated');return NextResponse.json({ok:true});}
 const sourceAction=route.match(/^sources\/([\w-]+)\/(sync|detach|erase|cancel)$/);if(sourceAction){const id=z.uuid().parse(sourceAction[1]),action=sourceAction[2];const source=(await db.query('SELECT * FROM sources WHERE id=$1 FOR UPDATE',[id])).rows[0];if(!source)fail('Source not found',404);
 if(action==='sync'){if(source.status!=='active')fail('Detached sources cannot sync');if((await db.query("SELECT id FROM jobs WHERE source_id=$1 AND status IN ('queued','running')",[id])).rowCount)fail('An import is already queued');await db.query('INSERT INTO jobs(id,tenant_id,source_id) VALUES($1,$2,$3)',[randomUUID(),tenant,id]);}
 if(action==='cancel'||action==='detach'){await db.query("UPDATE jobs SET status='cancelled',lease=NULL WHERE source_id=$1 AND status IN ('queued','running')",[id]);if(action==='detach')await db.query("UPDATE sources SET status='detached' WHERE id=$1",[id]);}
 if(action==='erase'){if(data.confirm!=='ERASE')fail('Type ERASE to confirm');await recentSession(db,s.user_id,s.token_hash);await queueErasure(db,tenant,s.user_id,id,source.kind==='upload'?[source.locator]:[]);const strip=(p:Profile)=>({...p,sections:p.sections.map(section=>({...section,facts:section.facts.filter(f=>f.sourceId!==id)}))});await db.query('UPDATE drafts SET content=$1,revision=revision+1 WHERE tenant_id=$2',[strip(draft.content),tenant]);const affected=(await db.query('SELECT id,content FROM versions')).rows.filter(v=>v.content.sections.some((section:Profile['sections'][number])=>section.facts.some(f=>f.sourceId===id))).map(v=>v.id);if(affected.includes(draft.current_version))await db.query('UPDATE drafts SET current_version=NULL WHERE tenant_id=$1',[tenant]);await db.query('DELETE FROM versions WHERE id=ANY($1::uuid[])',[affected]);await db.query('DELETE FROM idempotency');await db.query('DELETE FROM sources WHERE id=$1',[id]);}
 await audit(`Source ${action}`);return NextResponse.json({ok:true});}
 return NextResponse.json({error:'Not found'},{status:404});});
 }catch(e){
 if((e as {code?:string})?.code==='P4290'){
  console.warn(JSON.stringify({event:'queue_rejected',status:429}));
  return NextResponse.json({error:'Import queue full. Retry later.'},{status:429,headers:{'Retry-After':'30'}});
 }
 const error=e as Error & {status?:number};const status=error.status??(e instanceof z.ZodError||e instanceof SyntaxError?400:500);return NextResponse.json({error:status===500?'Request could not complete. Please retry.':e instanceof z.ZodError?'Check the submitted fields.':error.message},{status});}}
export const GET=handler;export const POST=handler;
