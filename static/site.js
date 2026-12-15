/* Shared helpers and small page behaviours (header menu, home filter, login, account). */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const BOOT = JSON.parse(($('#boot') || {}).textContent || '{}');

  function toast(message, error = false) {
    const t = $('#toast');
    if (!t) return;
    t.textContent = message;
    t.className = 'toast show' + (error ? ' error' : '');
    clearTimeout(window.__toastTimer);
    window.__toastTimer = setTimeout(() => (t.className = 'toast'), 4200);
  }

  async function api(url, opt = {}) {
    const r = await fetch(url, { credentials: 'same-origin', ...opt });
    if (!r.ok) {
      let d = {};
      try { d = await r.json(); } catch { /* not json */ }
      const err = new Error(d.detail || `Request failed (${r.status})`);
      err.status = r.status;
      throw err;
    }
    return r;
  }

  async function postJSON(url, body) {
    const r = await api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    return r.json();
  }

  function fmtBytes(n) {
    if (n == null) return '';
    let v = Number(n);
    for (const u of ['B', 'KB', 'MB', 'GB']) {
      if (v < 1024 || u === 'GB') return `${v.toFixed(u === 'B' ? 0 : 1)} ${u}`;
      v /= 1024;
    }
  }

  function fmtTime(sec) {
    if (sec == null || !isFinite(sec)) return '';
    sec = Math.max(0, Math.round(sec));
    if (sec < 60) return `${sec}s`;
    const m = Math.floor(sec / 60);
    return m < 60 ? `${m}m ${sec % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
  }

  function escapeHtml(v) {
    return String(v ?? '').replace(/[&<>'"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[c]));
  }

  function pushAd(container) {
    // Fill any AdSense units inside a freshly inserted container.
    if (!container || !BOOT.ads || !BOOT.ads.show) return;
    $$('ins.adsbygoogle', container).forEach(() => {
      try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch { /* blocked */ }
    });
  }

  window.NT = { $, $$, BOOT, toast, api, postJSON, fmtBytes, fmtTime, escapeHtml, pushAd };

  // In-house: ask each person their name once, so the admin report shows who did what.
  const getName = () => {
    const m = document.cookie.match(/(?:^|; )sv_name=([^;]*)/);
    try { return m ? decodeURIComponent(m[1]) : ''; } catch { return ''; }
  };
  const setName = name => {
    document.cookie = `sv_name=${encodeURIComponent(name)}; max-age=${60 * 60 * 24 * 365 * 2}; path=/; samesite=lax`;
  };
  function showName() {
    const chip = $('#nameChip');
    if (!chip) return;
    const n = getName();
    chip.classList.remove('hidden');
    $('#nameText').textContent = n || 'Add your name';
    $('#nameInitial').textContent = n ? n[0].toUpperCase() : '?';
  }
  function askName(force) {
    if (!BOOT.ask_name || (!force && (getName() || sessionStorage.getItem('sv_name_skip')))) return;
    const wrap = document.createElement('div');
    wrap.className = 'modal';
    wrap.innerHTML = `<form class="modal-card" role="dialog" aria-modal="true" aria-labelledby="nameTitle">
        <h2 id="nameTitle">What's your name?</h2>
        <p class="muted">It's shown in the admin's activity report next to the tasks you run. You only need to type it once on this computer.</p>
        <input name="n" maxlength="40" autocomplete="name" placeholder="e.g. Priya, Accounts" value="${escapeHtml(getName())}">
        <div class="modal-actions"><button class="btn text" type="button" data-skip>${force ? 'Cancel' : 'Skip'}</button><button class="btn primary" type="submit">Save</button></div>
      </form>`;
    document.body.appendChild(wrap);
    const input = $('input', wrap);
    setTimeout(() => input.focus(), 50);
    const close = () => wrap.remove();
    $('[data-skip]', wrap).addEventListener('click', () => { if (!force) sessionStorage.setItem('sv_name_skip', '1'); close(); });
    wrap.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
    $('form', wrap).addEventListener('submit', e => {
      e.preventDefault();
      const v = input.value.replace(/[<>"]/g, '').trim().slice(0, 40);
      if (!v) { input.focus(); return; }
      setName(v);
      showName();
      close();
      toast(`Thanks, ${v}.`);
    });
  }
  if (BOOT.ask_name) {
    showName();
    const chip = $('#nameChip');
    if (chip) chip.addEventListener('click', () => askName(true));
    askName(false);
  }

  // Server-rendered ad units
  document.addEventListener('DOMContentLoaded', () => pushAd(document.querySelector('main')));

  // Header: "All tools" menu and mobile menu
  const menu = $('.menu');
  if (menu) {
    const btn = $('.menu-btn', menu);
    btn.addEventListener('click', e => {
      e.stopPropagation();
      const open = menu.classList.toggle('open');
      btn.setAttribute('aria-expanded', String(open));
    });
    document.addEventListener('click', e => { if (!menu.contains(e.target)) { menu.classList.remove('open'); btn.setAttribute('aria-expanded', 'false'); } });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') { menu.classList.remove('open'); btn.setAttribute('aria-expanded', 'false'); } });
  }
  const burger = $('.burger');
  if (burger) burger.addEventListener('click', () => $('.site-header').classList.toggle('open'));

  // Home: category chips and search
  if (BOOT.page === 'home') {
    const cards = $$('.tool-card');
    let cat = 'all';
    const apply = () => {
      const q = ($('#toolSearch').value || '').trim().toLowerCase();
      let shown = 0;
      cards.forEach(c => {
        const okCat = cat === 'all' || c.dataset.cat === cat;
        const okQ = !q || c.textContent.toLowerCase().includes(q);
        c.classList.toggle('hidden', !(okCat && okQ));
        if (okCat && okQ) shown++;
      });
      $('#noTools').classList.toggle('hidden', shown > 0);
    };
    $$('.chip').forEach(ch => ch.addEventListener('click', () => {
      cat = ch.dataset.cat;
      $$('.chip').forEach(x => x.classList.toggle('active', x === ch));
      apply();
    }));
    $('#toolSearch').addEventListener('input', apply);
  }

  // Login / signup
  const authForm = $('#authForm');
  if (authForm) {
    authForm.addEventListener('submit', async e => {
      e.preventDefault();
      const kind = authForm.dataset.kind;
      const data = Object.fromEntries(new FormData(authForm).entries());
      const errBox = $('#authError');
      errBox.classList.add('hidden');
      const btn = $('button[type="submit"]', authForm);
      btn.disabled = true;
      try {
        await postJSON(`/api/auth/${kind}`, data);
        const next = new URLSearchParams(location.search).get('next');
        location.href = next && next.startsWith('/') && !next.startsWith('//') ? next : '/account';
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove('hidden');
      } finally {
        btn.disabled = false;
      }
    });
  }

  // Account page
  const logoutBtn = $('#logoutBtn');
  if (logoutBtn) logoutBtn.addEventListener('click', async () => {
    await postJSON('/api/auth/logout');
    location.href = '/';
  });
  const pwForm = $('#passwordForm');
  if (pwForm) pwForm.addEventListener('submit', async e => {
    e.preventDefault();
    const box = $('#pwError');
    box.classList.add('hidden');
    try {
      await postJSON('/api/auth/change-password', Object.fromEntries(new FormData(pwForm).entries()));
      toast('Password updated. Please log in again.');
      setTimeout(() => (location.href = '/login'), 1200);
    } catch (err) {
      box.textContent = err.message;
      box.classList.remove('hidden');
    }
  });
})();
