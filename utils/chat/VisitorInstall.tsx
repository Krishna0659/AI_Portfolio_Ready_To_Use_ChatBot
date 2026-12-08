'use client';
import {useState} from 'react';

type Props={
  tenant:string;
  version?:{id:string;number:number;content:{displayName:string}};
  ready:boolean;
  config?:{id:string;owner:string;origin:string;version:string};
  busy:boolean;
  change:(data:object)=>Promise<void>;
};
export default function VisitorInstall({tenant,version,ready,config,busy,change}:Props){
  const [origin,setOrigin]=useState(config?.origin??'');
  const [copied,setCopied]=useState(false);
  const active=ready && config && config.version===version?.id;
  const script=active?`${window.location.origin}/visitor.js?site=${tenant}.${config.owner}.${config.id}`:'';
  const snippet=`<script defer src="${script}"></script>`;
  return <section className="panel install-panel"><h2>Add chat to your website</h2>
    <ol><li>In Sources, import a resource and add its evidence to the draft.</li>
      <li>Enable RAG in Settings. In Review, keep only information visitors may read, then approve and publish the version. Wait for synchronization.</li>
      <li>Enter your website address here and enable visitor chat for that version.</li>
      <li>Paste the script before the closing body tag in your site-wide layout, publish your website, then open the chat as a visitor.</li></ol>
    <form onSubmit={e=>{e.preventDefault();if(version)void change({enabled:true,origin:origin.trim(),version:version.id});}}>
      <label>Website origin<input type="url" required placeholder="https://your-website.com" value={origin} onChange={e=>setOrigin(e.target.value)}/></label>
      {version&&<p>Visitors can ask about all content in “{version.content.displayName}”, version {version.number}.</p>}
      <button disabled={!ready||busy}>Enable visitor chat for this version</button>
    </form>
    {active&&<><p>Enabled for {config.origin}. Copy this script into your website.</p>
      <textarea aria-label="Installation code" readOnly value={snippet} onFocus={e=>e.target.select()}/>
      <button onClick={async()=>{try{await navigator.clipboard.writeText(snippet);setCopied(true);}catch{setCopied(false);}}}>{copied?'Copied':'Copy installation code'}</button>
      <details><summary>My site asks for a script URL</summary><p>Copy this URL into the widget setting on your website. For the KashiRiverSide integration, set SITESAGE_WIDGET_URL in the hosting project and redeploy.</p>
      <input aria-label="Widget script URL" readOnly value={script} onFocus={e=>e.target.select()}/></details></>}
    {config&&<button disabled={busy} onClick={()=>void change({enabled:false})}>Disable visitor chat</button>}
  </section>;
}
