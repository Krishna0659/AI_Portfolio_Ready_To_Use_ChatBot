(() => {
  const script = document.currentScript;
  if (!script || document.getElementById('sitesage-visitor')) return;
  const url = new URL(script.src);
  const site = url.searchParams.get('site');
  if (!site) return;
  const host = document.createElement('div');
  host.id = 'sitesage-visitor';
  document.body.append(host);
  const root = host.attachShadow({mode:'open'});
  root.innerHTML = `<style>
    :host{position:fixed;bottom:1rem;right:1rem;z-index:2147483000;font:16px/1.45 system-ui;color:#211d29}
    details{display:grid;justify-items:end}summary,button{background:#342744;color:white;border:0;border-radius:1.5rem;padding:.65rem 1rem;font:inherit;cursor:pointer}
    summary{list-style:none;width:max-content}form{margin-top:.5rem;width:min(20rem,calc(100vw - 4rem));background:white;padding:1rem;border:1px solid #ccc;border-radius:1rem;box-shadow:0 4px 24px #0002}
    textarea{box-sizing:border-box;width:100%;font:inherit;margin:.5rem 0}output{display:block;white-space:pre-wrap;overflow:auto;max-height:30vh}
    </style><details><summary>Ask a question</summary><form><label>Your question<textarea required maxlength="1000" rows="2"></textarea></label><button>Ask</button><output aria-live="polite"></output></form></details>`;
  const form = root.querySelector('form');
  const button = root.querySelector('button');
  const output = root.querySelector('output');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const question = form.querySelector('textarea').value.trim();
    if (!question || button.disabled) return;
    button.disabled = true;
    output.textContent = 'Checking the knowledge base…';
    try {
      const response = await fetch(new URL('/api/visitor/' + encodeURIComponent(site), url), {
        method:'POST', credentials:'omit', body:question
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      const sources = [...new Set(data.sources || [])];
      output.textContent = data.answer + (sources.length ? '\n\nSources · ' + sources.join(', ') : '');
    } catch (error) {
      output.textContent = error.message || 'Chat is unavailable. Please try again.';
    } finally {
      button.disabled = false;
    }
  });
})();
