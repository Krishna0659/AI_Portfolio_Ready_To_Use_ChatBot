'use client';
import {useEffect,useId,useRef,useState,type ReactNode} from 'react';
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
    if(busy||!value.trim())return;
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
  return <><h2>How can I help you?</h2><p>Ask about SiteSage setup, or try a suggestion.</p>
    <div className="sage-prompts">{guides.slice(0,3).map(guide=><button type="button" disabled={busy} key={guide.question} onClick={()=>answer(guide.question)}>{guide.question}</button>)}</div>
    <form onSubmit={e=>{e.preventDefault();if(question.trim())answer(question.trim());}}>
      <input aria-label="Your question" aria-describedby="sage-help-enter" placeholder="Type your question…" enterKeyHint="send" inputMode="text" required maxLength={500} value={question} onChange={e=>setQuestion(e.target.value)} readOnly={busy}/>
      <p className="sage-enter" id="sage-help-enter">Press Enter to send</p></form>
    <p className="sage-help-reply" role="status">{reply}</p>{sources.length>0&&<p>Sources · {[...new Set(sources)].join(', ')}</p>}<a href="/workspace">Open your workspace</a></>;
}

export default function FloatingChat({children}:{children?:ReactNode}){
  const [open,setOpen]=useState(false);
  const [ready,setReady]=useState(false);
  const launcher=useRef<HTMLButtonElement>(null);
  const panel=useRef<HTMLDivElement>(null);
  const close=useRef<HTMLButtonElement>(null);
  const panelId=useId();
  function dismiss(){setOpen(false);launcher.current?.focus();}
  useEffect(()=>setReady(true),[]);
  useEffect(()=>{
    if(!open)return;
    const input=panel.current?.querySelector<HTMLInputElement>('input:not([readonly])');
    const pointerIsFine=window.matchMedia('(pointer: fine)').matches;
    (pointerIsFine&&input?input:close.current)?.focus({preventScroll:true});
  },[open]);
  return <aside className="sage-float" aria-label="SiteSage chat" onKeyDown={e=>{if(open&&e.key==='Escape'){e.preventDefault();e.stopPropagation();dismiss();}}}>
    <div className="sage-pop" role="dialog" aria-label={children?'Workspace chat':'SiteSage help'} ref={panel} id={panelId} hidden={!open}>
      <button className="sage-dismiss" ref={close} onClick={dismiss} aria-label="Close chat">×</button>
      {children??<LandingHelp/>}
    </div>
    <button className="sage-launch" ref={launcher} disabled={!ready} aria-label={open?'Hide chat':'Open SiteSage chat'} aria-expanded={open} aria-controls={panelId} onClick={()=>open?dismiss():setOpen(true)}>
      <span className="sage-orb" aria-hidden="true">
        <svg viewBox="0 0 32 32" fill="none" focusable="false">
          <path d="M16 5a10.5 10.5 0 0 0-9.2 15.6l-1.3 4.9 5.1-1.4A10.5 10.5 0 1 0 16 5Z" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round"/>
          <path d="m16 10.4 1.4 3.7 3.7 1.4-3.7 1.4-1.4 3.7-1.4-3.7-3.7-1.4 3.7-1.4 1.4-3.7Z" fill="currentColor"/>
        </svg>
      </span>
    </button>
  </aside>;
}
