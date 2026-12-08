'use client';
import {useEffect,useRef,useState,type ReactNode} from 'react';
import './floating.css';
import {asksForInstallation,installationAnswer,asksAboutSiteSage,productOverview} from './installation';

const guides=[
  {question:'How do I get started?',match:/start|sign|login|account|what is|work space|workspace/i,answer:'Open your workspace and sign in with Google. In Sources, add a website, GitHub repository or document.'},
  {question:'How do I add a source?',match:/source|import|upload|document|github|resource/i,answer:'Open Sources, choose the source type and start the import. Once it finishes, review the captured evidence and add the details you want to your draft.'},
  {question:'How do I install chat on my site?',match:/install|embed|widget|my site|my website|attach/i,answer:'Enable RAG in Settings. Review, approve and publish your knowledge. Once it synchronizes, open Settings → Add chat to your website, enter your website origin and copy the installation script into your website layout.'},
  {question:'What can my chatbot answer?',match:/answer|knowledge|publish|approve|rag|chat/i,answer:'Workspace chat draws from the approved version you published. Its answers cite those sources. If the version has too little information, chat tells you.'}
];

function LandingHelp(){
  const [question,setQuestion]=useState('');
  const [reply,setReply]=useState('');
  const [busy,setBusy]=useState(false);
  const [sources,setSources]=useState<string[]>([]);
  const publicSite=process.env.NEXT_PUBLIC_SITESAGE_HELP_WIDGET_ID;
  async function answer(value:string){
    setQuestion(value);
    if(asksAboutSiteSage(value)){setSources([]);setReply(productOverview);return;}
    if(asksForInstallation(value)){setSources([]);setReply(installationAnswer);return;}
    if(publicSite){
      setBusy(true);setReply('Checking SiteSage knowledge…');setSources([]);
      try{
        const response=await fetch('/api/visitor/'+encodeURIComponent(publicSite),{method:'POST',credentials:'omit',body:value});
        const data=await response.json();
        if(!response.ok)throw Error(data.error||'Chat is temporarily unavailable.');
        setReply(data.answer);setSources(data.sources??[]);
      }catch(error){setReply(error instanceof Error?error.message:'Please try again.');}
      finally{setBusy(false);}
      return;
    }
    setReply(guides.find(guide=>guide.question===value)?.answer ??
      [...guides.slice(2,3),guides[1],guides[0],guides[3]].find(guide=>guide.match.test(value))?.answer ??
      'I can help with SiteSage setup, importing sources, publishing and installing chat. To ask about your own content, open your workspace.');
  }
  return <><h2>SiteSage help</h2><p>Ask about setup, or pick a question.</p>
    <div className="sage-prompts">{guides.slice(0,3).map(guide=><button type="button" disabled={busy} key={guide.question} onClick={()=>answer(guide.question)}>{guide.question}</button>)}</div>
    <form onSubmit={e=>{e.preventDefault();if(question.trim())answer(question.trim());}}>
      <label>Your question<input maxLength={500} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
      <button disabled={busy||!question.trim()}>Ask</button></form>
    <p role="status">{reply}</p>{sources.length>0&&<p>Sources · {[...new Set(sources)].join(', ')}</p>}<a href="/workspace">Open your workspace</a></>;
}

export default function FloatingChat({children}:{children?:ReactNode}){
  const [open,setOpen]=useState(false);
  const [ready,setReady]=useState(false);
  const launcher=useRef<HTMLButtonElement>(null);
  const close=useRef<HTMLButtonElement>(null);
  function dismiss(){setOpen(false);launcher.current?.focus();}
  useEffect(()=>setReady(true),[]);
  useEffect(()=>{if(open)close.current?.focus();},[open]);
  return <aside className="sage-float" aria-label="SiteSage chat" onKeyDown={e=>{if(open&&e.key==='Escape')dismiss();}}>
    <div className="sage-pop" role="dialog" aria-label={children?'Workspace chat':'SiteSage help'} id="sage-floating-chat" hidden={!open}>
      <button className="sage-dismiss" ref={close} onClick={dismiss} aria-label="Close chat">×</button>
      {children??<LandingHelp/>}
    </div>
    <button className="sage-launch" ref={launcher} disabled={!ready} aria-label={open?'Hide chat':'Open chat with Jigglypuff'} aria-expanded={open} aria-controls="sage-floating-chat" onClick={()=>open?dismiss():setOpen(true)}>
      <img src="/jigglypuff.png" alt="" width="64" height="64"/>
    </button>
  </aside>;
}
