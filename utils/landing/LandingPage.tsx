'use client';
import FloatingChat from '../chat/FloatingChat';
import { useEffect, useState } from 'react';
import dynamic from 'next/dynamic';
import Lenis from 'lenis';
import './landing.css';
import StoryMotion from './StoryMotion';
import ProductShowcase from './ProductShowcase';
const Landscape=dynamic(()=>import('./Landscape'),{ssr:false});

export function LandingAction({children='Open workspace'}:{children?:React.ReactNode}) {return <a className="lp-action" href="/workspace">{children}<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="M4 6v6a3 3 0 0 0 3 3h13m-5-5 5 5-5 5"/></svg></a>}
export function LandingNavigation(){const[open,setOpen]=useState(false);return <header className="lp-nav" onKeyDown={event=>{if(event.key==="Escape"){setOpen(false);event.currentTarget.querySelector<HTMLButtonElement>(".lp-menu")?.focus();}}}><a className="lp-brand" href="#top" aria-label="SiteSage home">Site<span>Sage</span></a><button className="lp-menu" aria-expanded={open} aria-controls="landing-links" onClick={()=>setOpen(!open)}> {open?'Close':'Menu'}</button><nav id="landing-links" data-open={open} aria-label="Landing page"><a href="#approach" onClick={()=>setOpen(false)}>Approach</a><a href="#workflow" onClick={()=>setOpen(false)}>The workspace</a></nav><LandingAction/></header>}
export function WorkflowPreview(){const[tab,setTab]=useState(0);const stages=[{name:'Collect',title:'A place for every source.',body:'Import a website, a GitHub README, or a document.',rows:['Website page','GitHub README','Reference document']},{name:'Review',title:'Keep the information that matters.',body:'Read the evidence. Choose what belongs in your draft.',rows:['Inspect captured evidence','Select details for your draft','Edit your knowledge']},{name:'Approve',title:'Your word. Your final say.',body:'Approve a version, then export it as JSON or Markdown.',rows:['Review your changes','Approve a knowledge version','Export your knowledge']}];const current=stages[tab];return <section className="lp-workflow" id="workflow"><div className="lp-section-heading"><h2>Your content.<br/><em>In context.</em></h2><p>From website pages to a reviewed knowledge base.</p></div><div className="lp-demo"><div className="lp-demo-copy"><h3>{current.title}</h3><p>{current.body}</p><div className="lp-tabs" role="tablist" aria-label="Workflow stages">{stages.map((stage,i)=><button key={stage.name} role="tab" id={`stage-${i}`} aria-controls="stage-panel" aria-selected={tab===i} tabIndex={tab===i?0:-1} onKeyDown={e=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){e.preventDefault();const next=e.key==='Home'?0:e.key==='End'?2:(tab+(e.key==='ArrowRight'?1:2))%3;setTab(next);document.getElementById(`stage-${next}`)?.focus();}}} onClick={()=>setTab(i)}>{stage.name}</button>)}</div></div><div className="lp-product" id="stage-panel" role="tabpanel" aria-labelledby={`stage-${tab}`}><div className="lp-product-bar">SiteSage <span>Workflow preview</span></div><h4>{current.name}</h4>{current.rows.map((row,i)=><div className="lp-product-row" key={row}><span className="lp-product-number">0{i+1}</span>{row}<span aria-hidden="true">↗</span></div>)}<p>Evidence first. Approval always.</p></div></div></section>}
export function LandingFooter() {
  return (
    <footer className="lp-footer">
      <h2>Put your<br /><em>content to work.</em></h2>
      <div>
        <p>Your sources. Your website.<br />You decide what makes the cut.</p>
        <LandingAction>Open your workspace</LandingAction>
        <nav className="lp-footer-contact" aria-label="Contact Krishna Gaur">
          <p>Built by <strong>Krishna Gaur</strong></p>
          <ul>
            <li><a href="mailto:gaur54827@gmail.com">gaur54827@gmail.com</a></li>
            <li><a href="https://www.linkedin.com/in/krishna-gaur-19252b322">LinkedIn</a></li>
            <li><a href="tel:+917307379811">+91 7307379811</a></li>
          </ul>
        </nav>
      </div>
      <div className="lp-footer-bottom"><a href="#top">SiteSage</a><span>Built around your website.</span><a href="#workflow">Explore the workspace</a></div>
    </footer>
  );
}
export default function LandingPage(){const[reduced,setReduced]=useState(true);const[lowQuality,setLowQuality]=useState(false);useEffect(()=>{const query=matchMedia('(prefers-reduced-motion: reduce)');const update=()=>setReduced(query.matches);update();query.addEventListener('change',update);return()=>query.removeEventListener('change',update);},[]);useEffect(()=>{if(reduced)return;const lenis=new Lenis({anchors:true,smoothWheel:true});let frame=0;const tick=(time:number)=>{lenis.raf(time);frame=requestAnimationFrame(tick);};frame=requestAnimationFrame(tick);return()=>{cancelAnimationFrame(frame);lenis.destroy();};},[reduced]);return <div className="lp" id="top" data-reduced={reduced}><a className="lp-skip" href="#workflow">Skip to product details</a><LandingNavigation/><main><div className="lp-story" data-story><div className="lp-stage"><Landscape reduced={reduced} lowQuality={lowQuality}/><div className="lp-shade"/><StoryMotion reduced={reduced}/></div><section className="lp-chapter lp-hero"><div className="lp-hero-intro"><p>Answers grounded in<br/>the content you already have.</p><LandingAction>Build your knowledge</LandingAction></div><h1><em>Your website,</em><span>ready to<br/>answer.</span></h1><a className="lp-scroll" href="#approach">Scroll to discover ↓</a></section><section className="lp-chapter lp-approach" id="approach"><h2>Many sources.<br/><em>One knowledge base.</em></h2><p>Bring your website, GitHub and documents into one place.</p></section><section className="lp-chapter lp-review"><h2>Shaped by evidence.<br/><em>Approved by you.</em></h2><p>Review every detail before it becomes chatbot knowledge.</p></section></div><WorkflowPreview/><ProductShowcase/><section className="lp-principles"><h2>Nothing answers for you<br/><em>until you say so.</em></h2><div><p>Imports stay separate from your draft.</p><p>Approval creates a saved version.</p><p>To add chat to your site, publish the reviewed version, open Settings and copy the visitor chat script into your website layout.</p></div></section><LandingFooter/></main><FloatingChat/><div className="lp-controls"><button aria-pressed={reduced} onClick={()=>setReduced(!reduced)}>{reduced?'Enable motion':'Pause motion'}</button><button aria-pressed={lowQuality} onClick={()=>setLowQuality(!lowQuality)}>{lowQuality?'Quality: low':'Quality: high'}</button></div></div>}
