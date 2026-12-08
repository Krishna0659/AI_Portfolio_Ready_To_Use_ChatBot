export const installationAnswer = 'In Sources, open the uploaded document and add the evidence you want visitors to see to your draft. In Settings, enable RAG and save. In Review, check the draft, approve it and select publishing. Once synchronization finishes, open Settings → Add chat to your website, enter your site’s HTTPS origin and enable visitor chat for that version. Copy the installation script into your site-wide layout before the closing </body> tag, then deploy your website.';

export function asksForInstallation(question:string){
  const action=/\b(connect|attach|add|put|install|embed|integrate|integration|deploy|enable|set up|setup|link)\b/i;
  const chat=/\b(chat\s?bot|bot|chat|widget|sitesage)\b/i;
  const instructions=/\b(how|where|can i|do i|should i|help|steps|instructions|my|our)\b/i;
  return instructions.test(question) && chat.test(question) &&
    (action.test(question) || /\b(embed|installation) (code|script|snippet)\b/i.test(question));
}
