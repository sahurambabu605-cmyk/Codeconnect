'use strict';
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LANGS = {javascript:'JavaScript', python:'Python', c:'C', cpp:'C++', java:'Java', html:'HTML/CSS'};
const SAMPLES = {
  javascript:'console.log("Hello, CodeConnect!");',
  python:'print("Hello, CodeConnect!")',
  c:'#include <stdio.h>\nint main(void) {\n    puts("Hello, CodeConnect!");\n    return 0;\n}',
  cpp:'#include <iostream>\nint main() {\n    std::cout << "Hello, CodeConnect!\\n";\n}',
  java:'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello, CodeConnect!");\n    }\n}',
  html:'<style>h1 { color: #8b5cf6; font-family: sans-serif }</style>\n<h1>Hello, CodeConnect!</h1>'
};
let me = null, draft = {language:'javascript', code:SAMPLES.javascript, stdin:''};

async function api(path, data, method) {
  const opt = {method: method || (data ? 'POST' : 'GET'), headers:{'X-CC':'1'}};
  if (data instanceof FormData) opt.body = data;
  else if (data) { opt.body = JSON.stringify(data); opt.headers['Content-Type'] = 'application/json'; }
  const r = await fetch('/api/' + path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Something went wrong.');
  return j;
}
function toast(m) {
  const t = $('#toast'); t.textContent = m; t.style.display = 'block';
  clearTimeout(t.timer); t.timer = setTimeout(() => t.style.display = 'none', 3500);
}
const when = t => {
  const s = Date.now() / 1000 - t;
  return s < 60 ? 'just now' : s < 3600 ? `${s/60|0}m` : s < 86400 ? `${s/3600|0}h` : new Date(t*1000).toLocaleDateString();
};
const avatar = (u, cls = '') => u.avatar ? `<img class="avatar ${cls}" src="${esc(u.avatar)}" alt="">`
  : `<span class="avatar ${cls}">${esc(u.username[0].toUpperCase())}</span>`;
const userLink = n => `<a href="#/u/${esc(n)}">@${esc(n)}</a>`;
const mentions = s => esc(s).replace(/(^|\s)@(\w{3,20})/g, '$1<a href="#/u/$2">@$2</a>');
const options = (sel, blank) => (blank ? `<option value="">${blank}</option>` : '') +
  Object.entries(LANGS).map(([k, v]) => `<option value="${k}" ${k === sel ? 'selected' : ''}>${v}</option>`).join('');

/* Small syntax highlighter: tokens are escaped one by one. */
function highlight(code, lang) {
  if (lang === 'html') return esc(code);
  const comment = lang === 'python' ? '#[^\\n]*' : '\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/';
  const re = new RegExp(`(${comment})|("(?:\\\\.|[^"\\\\\\n])*"|'(?:\\\\.|[^'\\\\\\n])*'|\`(?:\\\\.|[^\`\\\\])*\`)|\\b(\\d+(?:\\.\\d+)?)\\b|\\b(if|else|for|while|return|function|const|let|var|class|def|import|from|public|private|static|void|int|float|double|char|new|try|catch|except|async|await|include|in|of|break|continue|None|True|False|null|true|false|this|self)\\b`, 'g');
  let out = '', last = 0;
  for (const m of code.matchAll(re)) {
    const cls = m[1] ? 'c' : m[2] ? 's' : m[3] ? 'n' : 'k';
    out += esc(code.slice(last, m.index)) + `<span class="${cls}">${esc(m[0])}</span>`;
    last = m.index + m[0].length;
  }
  return out + esc(code.slice(last));
}

const postCard = p => `<article class="card" data-post="${p.id}">
  <div class="row">${avatar(p)}<div><b>${userLink(p.username)}</b><div class="mute">${when(p.created)}</div></div>
    <span class="chip">${esc(p.kind)}</span>${p.language ? `<span class="chip">${esc(LANGS[p.language] || p.language)}</span>` : ''}</div>
  <div class="content">${mentions(p.content)}</div>
  ${p.code ? `<pre><code>${highlight(p.code, p.language)}</code></pre><button class="ghost" data-act="open">Open in editor</button>` : ''}
  ${p.image ? `<img class="post-img" src="${esc(p.image)}" alt="Project image">` : ''}
  ${p.link ? `<p><a href="${esc(p.link)}" target="_blank" rel="noopener noreferrer">${esc(p.link)}</a></p>` : ''}
  <div class="row">
    <button class="ghost ${p.liked ? 'on' : ''}" data-act="like">♥ <span>${p.likes}</span></button>
    <a class="ghost" href="#/post/${p.id}"><button class="ghost">💬 ${p.comments}</button></a>
    <button class="ghost ${p.bookmarked ? 'on' : ''}" data-act="bookmark">🔖 Save</button>
    <button class="ghost" data-act="share">↗ Share</button>
    ${p.username === me.username ? '<button class="ghost" data-act="delete">Delete</button>' : ''}
  </div></article>`;

function bindPosts(el, posts) {
  el.querySelectorAll('[data-post]').forEach(card => {
    const p = posts.find(x => x.id == card.dataset.post);
    card.querySelectorAll('[data-act]').forEach(b => b.onclick = guard(async () => {
      const act = b.dataset.act;
      if (act === 'open') { draft = {language: LANGS[p.language] ? p.language : 'javascript', code:p.code, stdin:''}; location.hash = '#/editor'; }
      if (act === 'like' || act === 'bookmark') {
        const {on} = await api(`posts/${p.id}/${act}`, {});
        b.classList.toggle('on', on);
        if (act === 'like') { const s = $('span', b); s.textContent = +s.textContent + (on ? 1 : -1); }
      }
      if (act === 'share') {
        const link = `${location.origin}/#/post/${p.id}`;
        if (navigator.share) await navigator.share({title:'CodeConnect', url:link}).catch(() => {});
        else if (navigator.clipboard) { await navigator.clipboard.writeText(link); toast('Link copied'); }
        else prompt('Copy this link', link);
      }
      if (act === 'delete' && confirm('Delete this post?')) { await api('posts/' + p.id, null, 'DELETE'); card.remove(); }
    }));
  });
}
const guard = fn => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };
function onSubmit(form, fn) {
  form.onsubmit = guard(async e => {
    e.preventDefault();
    const btn = $('button:not([type=button])', form); btn.disabled = true;
    try { await fn(new FormData(form), Object.fromEntries(new FormData(form))); } finally { btn.disabled = false; }
  });
}
async function postList(el, query) {
  let offset = 0, all = [];
  el.innerHTML = '';
  const list = document.createElement('div'), more = document.createElement('button');
  more.className = 'ghost'; more.textContent = 'Load more'; el.append(list, more);
  const load = guard(async () => {
    const {posts} = await api(`posts?${query}&offset=${offset}`);
    offset += posts.length; all = all.concat(posts);
    const box = document.createElement('div'); box.innerHTML = posts.map(postCard).join('');
    bindPosts(box, all); list.append(box);
    if (!all.length) list.innerHTML = '<div class="card mute">No posts here yet.</div>';
    more.hidden = posts.length < 30;
  });
  more.onclick = load; await load();
}

/* ---------- pages ---------- */
const pages = {
  async home(v, tab = 'all') {
    v.innerHTML = `<form class="card" id="new">
      <textarea name="content" placeholder="Share an update or ask a question. Use @username to mention." required maxlength="5000"></textarea>
      <textarea name="code" class="mono" placeholder="Code snippet (optional)" spellcheck="false"></textarea>
      <div class="row"><select name="kind"><option value="post">Post</option><option value="snippet">Code snippet</option><option value="project">Project update</option><option value="question">Question</option></select>
      <select name="language">${options('', 'No language')}</select><input name="link" type="url" placeholder="Repo or project link"></div>
      <p class="mute">Project image (max 3 MB)</p><input type="file" name="image" accept="image/*">
      <button class="btn">Publish</button></form>
      <div class="row"><a href="#/home"><button class="ghost ${tab === 'all' ? 'on' : ''}">Everyone</button></a>
      <a href="#/home/following"><button class="ghost ${tab === 'following' ? 'on' : ''}">Following</button></a>
      <a href="#/home/saved"><button class="ghost ${tab === 'saved' ? 'on' : ''}">Saved</button></a></div><br><div id="feed"></div>`;
    onSubmit($('#new', v), async fd => { await api('posts', fd); route(); });
    await postList($('#feed', v), tab === 'following' ? 'feed=following' : tab === 'saved' ? 'saved=1' : '');
  },
  async post(v, id) {
    const {post, comments} = await api('posts/' + id);
    const tree = (parent, depth) => comments.filter(c => c.parent_id === parent).map(c =>
      `<div class="${depth ? 'reply' : ''}"><div class="card"><div class="row">${avatar(c)}${userLink(c.username)}<span class="mute">${when(c.created)}</span></div>
       <div class="content">${mentions(c.content)}</div><button class="ghost" data-reply="${c.id}" data-name="${esc(c.username)}">Reply</button></div>${tree(c.id, depth < 3 ? depth + 1 : 0)}</div>`).join('');
    v.innerHTML = postCard(post) + `<form class="card" id="cf"><div class="mute" id="to"></div><textarea name="content" placeholder="Write a comment" required maxlength="2000"></textarea><button class="btn">Comment</button></form>` + tree(null, 0);
    bindPosts(v, [post]);
    let parent = null;
    v.querySelectorAll('[data-reply]').forEach(b => b.onclick = () => {
      parent = +b.dataset.reply; $('#to').textContent = 'Replying to @' + b.dataset.name; $('#cf textarea').focus();
    });
    onSubmit($('#cf'), async (_, d) => { await api(`posts/${id}/comments`, {...d, parent_id:parent}); route(); });
  },
  async explore(v, term = '') {
    term = decodeURIComponent(term);
    const [{users, languages}, {projects}] = await Promise.all([api('explore?q=' + encodeURIComponent(term)), api('projects?q=' + encodeURIComponent(term))]);
    v.innerHTML = `<form class="row" id="search"><input name="q" type="search" value="${esc(term)}" placeholder="Search users, posts, projects, topics"><button class="btn">Search</button></form><br>
      <div class="card"><h3>Developers</h3>${users.map(u => `<div class="row">${avatar(u)}<div>${userLink(u.username)}<div class="mute">${esc(u.languages || u.bio.slice(0, 80))}</div></div></div>`).join('<br>') || '<span class="mute">No matches.</span>'}</div>
      <div class="card"><h3>Popular languages</h3><div class="row">${languages.map(l => `<a class="chip" href="#/language/${esc(encodeURIComponent(l.language))}">${esc(LANGS[l.language] || l.language)} · ${l.n}</a>`).join('') || '<span class="mute">Nothing yet.</span>'}</div></div>
      <div class="card"><h3>Projects</h3>${projects.slice(0, 5).map(projectItem).join('') || '<span class="mute">No matches.</span>'}</div>
      <div class="row"><h3>${term ? 'Matching posts' : 'Trending this week'}</h3></div><div id="feed"></div>
      ${term ? '' : '<h3>Coding discussions</h3><div id="qs"></div>'}`;
    onSubmit($('#search'), async (_, d) => { location.hash = '#/explore/' + encodeURIComponent(d.q); });
    await postList($('#feed'), term ? 'q=' + encodeURIComponent(term) : 'sort=trending');
    if (!term) await postList($('#qs'), 'kind=question');
  },
  async language(v, lang) {
    v.innerHTML = `<h2>${esc(LANGS[lang] || decodeURIComponent(lang))} posts</h2><div id="feed"></div>`;
    await postList($('#feed'), 'language=' + lang);
  },
  async editor(v) {
    const {snippets} = await api('snippets');
    v.innerHTML = `<h2>Code editor</h2><div class="card"><div class="row"><select id="lang">${options(draft.language)}</select><button class="btn" id="run">▶ Run</button><button class="ghost" id="stop" hidden>Stop</button><button class="ghost" id="save">Save snippet</button></div><br>
      <textarea id="code" class="mono" spellcheck="false" autocapitalize="off">${esc('\n' + draft.code)}</textarea>
      <div id="stdinbox"><textarea id="stdin" class="mono" placeholder="Program input (stdin)">${esc(draft.stdin)}</textarea></div>
      <p class="mute" id="note"></p><h3>Output</h3><pre id="out">Run your code to see output.</pre><iframe id="preview" sandbox="allow-scripts" title="Preview" hidden></iframe></div>
      <h3>Saved snippets</h3>${snippets.map(s => `<div class="card row"><b>${esc(s.title)}</b><span class="chip">${esc(LANGS[s.language] || s.language)}</span><button class="ghost" data-load="${s.id}">Open</button><button class="ghost" data-del="${s.id}">Delete</button></div>`).join('') || '<div class="card mute">None yet.</div>'}`;
    const code = $('#code'), lang = $('#lang'), out = $('#out'), frame = $('#preview'), stop = $('#stop');
    const setup = () => {
      const server = !['javascript','html'].includes(lang.value);
      $('#stdinbox').hidden = !server;
      $('#note').textContent = server ? 'Runs on an external sandbox service (Judge0). Do not put secrets in your code.' : 'Runs in an isolated sandbox inside your browser.';
      frame.hidden = lang.value !== 'html'; out.hidden = lang.value === 'html';
    };
    setup();
    lang.onchange = () => {
      if (!code.value.trim() || Object.values(SAMPLES).includes(code.value)) code.value = SAMPLES[lang.value];
      draft = {...draft, language:lang.value, code:code.value}; setup();
    };
    code.oninput = () => draft.code = code.value;
    $('#stdin').oninput = e => draft.stdin = e.target.value;
    code.onkeydown = e => {
      if (e.key === 'Tab' && !e.shiftKey) { e.preventDefault(); code.setRangeText('    ', code.selectionStart, code.selectionEnd, 'end'); draft.code = code.value; }
      if (e.key === 'Escape') code.blur();
    };
    stop.onclick = () => { frame.srcdoc = ''; stop.hidden = true; out.textContent += '\nStopped.'; };
    $('#run').onclick = guard(async () => {
      if (lang.value === 'html') { frame.srcdoc = code.value; return; }
      if (lang.value === 'javascript') return runJS(code.value, frame, out, stop);
      out.textContent = 'Running…';
      try {
        const r = await api('run', {language:lang.value, code:code.value, stdin:$('#stdin').value});
        out.textContent = [r.stdout, r.stderr].filter(Boolean).join('\n') + `\n[${r.status}]`;
      } catch (e) { out.textContent = e.message; }
    });
    $('#save').onclick = guard(async () => {
      const title = prompt('Snippet title');
      if (title) { await api('snippets', {title, language:lang.value, code:code.value}); toast('Saved'); route(); }
    });
    v.querySelectorAll('[data-load]').forEach(b => b.onclick = () => {
      const s = snippets.find(x => x.id == b.dataset.load); draft = {language:s.language, code:s.code, stdin:''}; route();
    });
    v.querySelectorAll('[data-del]').forEach(b => b.onclick = guard(async () => {
      if (confirm('Delete this snippet?')) { await api('snippets/' + b.dataset.del, null, 'DELETE'); route(); }
    }));
  },
  async projects(v) {
    const {projects} = await api('projects');
    v.innerHTML = `<h2>Projects</h2><form class="card" id="pf"><input name="title" placeholder="Project title" required maxlength="100"><textarea name="description" placeholder="What does it do?" required maxlength="1000"></textarea><input name="url" type="url" placeholder="https://github.com/you/repo"><input name="tags" placeholder="Tags, e.g. python, web"><button class="btn">Add project</button></form>
      ${projects.map(p => `<div class="card">${projectItem(p)}${p.username === me.username ? `<button class="ghost" data-del="${p.id}">Delete</button>` : ''}</div>`).join('') || '<div class="card mute">No projects yet.</div>'}`;
    onSubmit($('#pf'), async (_, d) => { await api('projects', d); route(); });
    v.querySelectorAll('[data-del]').forEach(b => b.onclick = guard(async () => {
      if (confirm('Delete this project?')) { await api('projects/' + b.dataset.del, null, 'DELETE'); route(); }
    }));
  },
  async notifications(v) {
    const {notifications} = await api('notifications');
    const words = {follow:'started following you', like:'liked your post', comment:'commented on your post', reply:'replied to your comment', mention:'mentioned you'};
    v.innerHTML = '<h2>Notifications</h2>' + (notifications.map(n => `<div class="card row">${avatar(n)}<span>${userLink(n.username)} ${words[n.kind]}</span>${n.post_id ? `<a href="#/post/${n.post_id}">View</a>` : ''}<span class="mute">${when(n.created)}${n.is_read ? '' : ' · new'}</span></div>`).join('') || '<div class="card mute">Nothing yet.</div>');
    $('nav .badge')?.remove();
  },
  async u(v, name) {
    const [{user:u}, {projects}] = await Promise.all([api('users/' + name), api('projects?user=' + name)]);
    const mine = u.username === me.username;
    const field = (label, val) => val ? `<p><span class="mute">${label}</span><br>${esc(val)}</p>` : '';
    const gh = u.github ? u.github.replace(/\/$/, '').split('/').pop() : '';
    v.innerHTML = `<div class="card"><div class="row">${avatar(u, 'big')}<div><h2>@${esc(u.username)}</h2>
      <button class="ghost" data-list="followers">${u.followers} followers</button> <button class="ghost" data-list="following">${u.following} following</button></div></div>
      <div class="content">${esc(u.bio)}</div>${field('Languages', u.languages)}${field('Skills and interests', u.skills)}${field('Achievements', u.achievements)}
      ${u.github ? `<p><a href="${esc(u.github)}" target="_blank" rel="noopener noreferrer">GitHub profile</a> <button class="ghost" id="repos">Show public repositories</button></p><div id="repolist"></div>` : ''}
      <div id="people"></div>${mine ? '<button class="ghost" id="edit">Edit profile</button> <button class="ghost" id="out">Log out</button>' : `<button class="btn" id="follow">${u.is_following ? 'Unfollow' : 'Follow'}</button>`}</div>
      <div id="editbox"></div>${projects.length ? '<h3>Projects</h3>' + projects.map(p => `<div class="card">${projectItem(p)}</div>`).join('') : ''}<h3>Posts</h3><div id="feed"></div>`;
    v.querySelectorAll('[data-list]').forEach(b => b.onclick = guard(async () => {
      const {users} = await api(`users/${u.username}/${b.dataset.list}`);
      $('#people').innerHTML = `<p>${users.map(x => userLink(x.username)).join(', ') || 'Nobody yet.'}</p>`;
    }));
    if (mine) {
      $('#out').onclick = logout;
      $('#edit').onclick = () => {
        $('#editbox').innerHTML = `<form class="card" id="ef"><textarea name="bio" placeholder="Bio" maxlength="500">${esc(u.bio)}</textarea>
          <input name="languages" placeholder="Languages you know" value="${esc(u.languages)}"><input name="skills" placeholder="Skills and interests" value="${esc(u.skills)}">
          <input name="achievements" placeholder="Achievements" value="${esc(u.achievements)}"><input name="github" placeholder="https://github.com/yourname" value="${esc(u.github)}">
          <p class="mute">Profile photo</p><input type="file" name="avatar" accept="image/*"><button class="btn">Save profile</button></form>`;
        onSubmit($('#ef'), async fd => { await api('me', fd); await refresh(); route(); });
      };
    } else $('#follow').onclick = guard(async () => { await api(`users/${u.username}/follow`, {}); route(); });
    if (gh) $('#repos').onclick = guard(async () => {
      const r = await fetch(`https://api.github.com/users/${encodeURIComponent(gh)}/repos?sort=updated&per_page=8`);
      if (!r.ok) throw new Error('Could not load repositories from GitHub.');
      $('#repolist').innerHTML = (await r.json()).map(x => `<p><a href="${esc(x.html_url)}" target="_blank" rel="noopener noreferrer">${esc(x.name)}</a> ${vscode(x.html_url)}<br><span class="mute">${esc(x.description || '')}</span></p>`).join('') || '<p class="mute">No public repositories.</p>';
    });
    await postList($('#feed'), 'user=' + u.username);
  }
};
const vscode = link => {
  const m = String(link).match(/^https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/?$/);
  return m ? `<a class="chip" href="https://vscode.dev/github/${esc(m[1])}" target="_blank" rel="noopener noreferrer">Open in VS Code (web)</a>` : '';
};
const projectItem = p => `<div><b>${esc(p.title)}</b> <span class="mute">by ${userLink(p.username)}</span><div class="content">${esc(p.description)}</div>
  ${p.tags ? `<span class="chip">${esc(p.tags)}</span> ` : ''}${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">View project</a> ${vscode(p.url)}` : ''}</div>`;

/* User JavaScript runs in a worker inside a sandboxed frame (opaque origin: no cookies, no app access). */
let jsListener;
function runJS(src, frame, out, stop) {
  removeEventListener('message', jsListener);
  const id = Math.random().toString(36).slice(2);
  out.textContent = ''; stop.hidden = false;
  const worker = `const send=(t,v)=>postMessage({t,v});
    const fmt=a=>a.map(x=>{if(typeof x==='string')return x;try{return JSON.stringify(x)??String(x)}catch{return String(x)}}).join(' ');
    for(const k of ['log','info','warn','error'])console[k]=(...a)=>send('log',fmt(a));
    onmessage=async e=>{try{await (new (Object.getPrototypeOf(async()=>{}).constructor)(e.data))();send('done')}catch(x){send('log',String(x));send('done')}};`;
  const boot = `const w=new Worker(URL.createObjectURL(new Blob([${JSON.stringify(worker)}],{type:'text/javascript'})));
    w.onmessage=e=>parent.postMessage({id:${JSON.stringify(id)},...e.data},'*');w.postMessage(${JSON.stringify(src).replace(/</g, '\\u003c')});`;
  let lines = 0;
  const timer = setTimeout(() => { if (frame.isConnected && !stop.hidden) { frame.srcdoc = ''; stop.hidden = true; out.textContent += '\nStopped after 5 seconds.'; } }, 5000);
  jsListener = e => {
    if (e.source !== frame.contentWindow || e.data.id !== id) return;
    if (e.data.t === 'log' && ++lines <= 500) out.textContent += e.data.v + '\n';
    if (e.data.t === 'done') { if (!lines) out.textContent = '(finished with no output)'; clearTimeout(timer); stop.hidden = true; }
  };
  addEventListener('message', jsListener);
  clearTimeout(runJS.timer); runJS.timer = timer;
  frame.srcdoc = `<script>${boot}<\/script>`;
}

/* ---------- auth and routing ---------- */
function authPage(mode, token) {
  const titles = {login:'Log in', signup:'Sign up', forgot:'Reset password', reset:'Choose a new password'};
  $('#app').innerHTML = `<div class="auth"><h1 class="brand">⟨/⟩ CodeConnect</h1><p class="mute">Connect. Code. Collaborate.</p><form class="card" id="af"><h2>${titles[mode]}</h2>
    ${mode === 'signup' ? '<input name="username" placeholder="Username" required autocomplete="username" pattern="[A-Za-z0-9_]{3,20}" title="3-20 letters, numbers or underscores">' : ''}
    ${mode !== 'reset' ? '<input name="email" type="email" placeholder="Email" required autocomplete="email">' : ''}
    ${mode !== 'forgot' ? `<input name="password" type="password" placeholder="Password (8+ characters)" required minlength="8" autocomplete="${mode === 'login' ? 'current-password' : 'new-password'}">` : ''}
    <button class="btn">${titles[mode]}</button></form>
    <p>${mode === 'login' ? '<a href="#/signup">Create an account</a> · <a href="#/forgot">Forgot password?</a>' : '<a href="#/login">Back to log in</a>'}</p></div>`;
  onSubmit($('#af'), async (_, d) => {
    await api(mode, {...d, token});
    if (mode === 'forgot') return toast('If that account exists, a reset link has been sent.');
    if (mode === 'reset') { toast('Password changed. Please log in.'); location.hash = '#/login'; return; }
    await refresh(); location.hash = '#/home'; route();
  });
}
const logout = guard(async () => { await api('logout', {}); me = null; location.hash = '#/login'; });
async function refresh() { me = (await api('me')).user; }

async function route() {
  const [name = 'home', arg] = location.hash.slice(2).split('/').filter(Boolean);
  removeEventListener('message', jsListener); clearTimeout(runJS.timer);
  if (name === 'reset') return authPage('reset', arg);
  await refresh();
  if (!me) return authPage(['signup','forgot'].includes(name) ? name : 'login');
  const page = name === 'profile' ? 'u' : Object.hasOwn(pages, name) ? name : 'home';
  const items = [['home','🏠','Home'],['explore','🔍','Explore'],['editor','⌨️','Editor'],['projects','📁','Projects'],['notifications','🔔','Alerts'],['profile','👤','Profile']];
  $('#app').innerHTML = `<div class="layout"><nav><div class="brand">⟨/⟩ CodeConnect</div>${items.map(([k, i, l]) =>
    `<a href="#/${k}" class="${name === k ? 'on' : ''}"><span>${i}</span>${l}${k === 'notifications' && me.unread ? ` <span class="badge">${me.unread}</span>` : ''}</a>`).join('')}<button id="navout">↩ Log out</button></nav><main></main></div>`;
  $('#navout').onclick = logout;
  const view = $('main');
  try { await pages[page](view, name === 'profile' ? me.username : arg); }
  catch (e) { view.innerHTML = `<div class="card">${esc(e.message)}</div>`; }
}
addEventListener('hashchange', route);
route().catch(e => toast(e.message));
