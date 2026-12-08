export const installationAnswer = 'In Sources, open the uploaded document and add the evidence you want visitors to see to your draft. In Settings, enable RAG and save. In Review, check the draft, approve it and select publishing. Once synchronization finishes, open Settings → Add chat to your website, enter your site’s HTTPS origin and enable visitor chat for that version. Copy the installation script into your site-wide layout before the closing </body> tag, then deploy your website.';

export function asksForInstallation(question:string){
  const action=/\b(connect|attach|add|put|install|embed|integrate|integration|deploy|enable|set up|setup|link)\b/i;
  const chat=/\b(chat\s?bot|bot|chat|widget|sitesage)\b/i;
  const instructions=/\b(how|where|can i|do i|should i|help|steps|instructions|my|our)\b/i;
  return instructions.test(question) && chat.test(question) &&
    (action.test(question) || /\b(embed|installation) (code|script|snippet)\b/i.test(question));
}

export const productOverview = 'SiteSage turns website pages, GitHub documentation and uploaded files into a chatbot for your website. You review and publish the information visitors may use. The chatbot answers questions from that approved content and cites its sources.';

export function asksAboutSiteSage(question:string){
  const topic=question.toLowerCase().replace(/[?!.,]/g,'').replace(/\s+/g,' ').trim();
  return /^(?:what (?:is|does|can) sitesage(?: (?:do|offer|help with))?|what sitesage (?:is|does|offers)|how does sitesage work|(?:tell me about|explain|describe) sitesage|what is sitesage (?:used for|for)|what are sitesage.s features)$/.test(topic);
}
