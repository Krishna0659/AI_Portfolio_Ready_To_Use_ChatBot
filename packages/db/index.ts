import pg from 'pg';
import {existsSync} from 'node:fs';
if(existsSync('.env.local'))process.loadEnvFile('.env.local');
// Public deployment requires explicit opt-in and a secure canonical origin.
const origin=new URL(process.env.APP_ORIGIN??'http://localhost:3000');
if(!['localhost','127.0.0.1'].includes(origin.hostname) &&
 (process.env.DEPLOYMENT_MODE!=='cloud'||origin.protocol!=='https:'||origin.username||origin.password||origin.pathname!=='/'||origin.search||origin.hash))
 throw Error('Cloud deployment requires DEPLOYMENT_MODE=cloud and a canonical HTTPS APP_ORIGIN.');
export function boundedInt(key:string,fallback:number,max:number){
 const value=Number(process.env[key]??fallback);
 if(!Number.isInteger(value)||value<1||value>max)throw Error('Invalid '+key);
 return value;
}
const timeouts={
 connectionTimeoutMillis:boundedInt('PG_CONNECT_MS',5000,60000),
 statement_timeout:boundedInt('PG_STATEMENT_MS',30000,300000),
 idle_in_transaction_session_timeout:boundedInt('PG_IDLE_TX_MS',60000,600000),
};
const globalDb=globalThis as unknown as {pool:pg.Pool;identityPool:pg.Pool;workerPool:pg.Pool};
export const pool=globalDb.pool??=new pg.Pool({connectionString:process.env.DATABASE_URL,...timeouts,max:boundedInt('PG_WEB_MAX',8,100)});
if(!process.env.IDENTITY_DATABASE_URL)throw Error('IDENTITY_DATABASE_URL must be configured separately from workspace access');
export const identityPool=globalDb.identityPool??=new pg.Pool({connectionString:process.env.IDENTITY_DATABASE_URL,...timeouts,max:boundedInt('PG_IDENTITY_MAX',4,100)});
if(!process.env.WORKER_DATABASE_URL)throw Error('WORKER_DATABASE_URL must be configured separately from workspace access');
export const workerPool=globalDb.workerPool??=new pg.Pool({connectionString:process.env.WORKER_DATABASE_URL,...timeouts,max:boundedInt('PG_WORKER_MAX',4,100)});
export async function identityTransaction<T>(tenant:string,fn:(db:pg.PoolClient)=>Promise<T>){const db=await identityPool.connect();try{await db.query('BEGIN');await db.query("SELECT set_config('app.tenant_id',$1,true)",[tenant]);const result=await fn(db);await db.query('COMMIT');return result;}catch(e){await db.query('ROLLBACK');throw e;}finally{db.release();}}
export async function transaction<T>(tenant:string,fn:(db:pg.PoolClient)=>Promise<T>){const db=await pool.connect();try{await db.query('BEGIN');await db.query("SELECT set_config('app.tenant_id',$1,true)",[tenant]);const result=await fn(db);await db.query('COMMIT');return result;}catch(e){await db.query('ROLLBACK');throw e;}finally{db.release();}}
