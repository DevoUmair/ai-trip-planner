/* Believe It AI UI: vanilla JS, no inline handlers or styles (strict CSP). All dynamic text is escaped. */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const FIELDS = {
    home_airport: { label: 'Home airport' }, hotel_stars: { label: 'Hotel class' }, budget_level: { label: 'Budget' },
    season: { label: 'Favourite season' }, cabin: { label: 'Flight cabin' },
  };
  const OPTIONS = {
    budget_level: [['budget', 'Budget'], ['mid', 'Mid-range'], ['luxury', 'Luxury']],
    season: [['summer', 'Summer'], ['winter', 'Winter'], ['spring', 'Spring'], ['autumn', 'Autumn']],
    cabin: [['economy', 'Economy'], ['premium_economy', 'Premium economy'], ['business', 'Business'], ['first', 'First']],
    hotel_stars: [[1, '1★'], [2, '2★'], [3, '3★'], [4, '4★'], [5, '5★']],
  };
  const pretty = (f, v) => (OPTIONS[f]?.find(o => String(o[0]) === String(v))?.[1]) ?? v;
  const EXAMPLES = ['8-day safari, any country', 'Beach escape, 7 days in Sri Lanka', '5 days in the hill country under $1,500', 'Cambodia and Vietnam, 12 days'];
  
  const S = { lastData: null, brand: { name: 'Believe It AI', company: 'Believe It Tours', tagline: '', whatsapp: '' }, token: sessionStorage.getItem('sp_token'), guest: sessionStorage.getItem('sp_guest') === '1', thread: null, timer: null };

  /* ---------------- api ---------------- */
  async function api(path, method = 'GET', body) {
    const r = await fetch(path, { method, headers: { 'Content-Type': 'application/json', ...(S.token ? { Authorization: 'Bearer ' + S.token } : {}) }, body: body ? JSON.stringify(body) : undefined });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401 && S.token) { logout(); throw new Error('Your session expired. Please sign in again.'); }
    if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Something went wrong. Please try again.');
    return j;
  }
  function toast(msg) { const t = document.createElement('div'); t.className = 'toast'; t.textContent = msg; $('#toasts').append(t); setTimeout(() => t.remove(), 3500); }

  /* ---------------- brand ---------------- */
  async function loadBrand() {
    try {
      const b = await (await fetch('/brand')).json();
      S.brand = { ...S.brand, ...b };
      document.title = `${b.name} · Travel concierge by ${b.company}`;
      $$('[data-brand]').forEach(el => { const v = b[el.dataset.brand]; if (v) el.textContent = v; });
    } catch { /* defaults already in the HTML */ }
  }
  // Booking at the company is by enquiry/WhatsApp: hand the approved plan over in one tap.
  function waLink(planMd, cls) {
    if (!S.brand.whatsapp) return '';
    const plain = String(planMd).replace(/\*\*/g, '').replace(/^#+\s*/gm, '').replace(/^_|_$/gm, '').replace(/\n{3,}/g, '\n\n').trim().slice(0, 900);
    const text = `Hello ${S.brand.company}! I planned this trip with ${S.brand.name} and would like a quote:\n\n${plain}${String(planMd).length > 900 ? '\n…' : ''}`;
    return `<a class="btn wa ${cls || ''}" target="_blank" rel="noopener noreferrer" href="https://wa.me/${esc(S.brand.whatsapp)}?text=${encodeURIComponent(text)}">Send to our team on WhatsApp</a>`;
  }

  /* ---------------- theme ---------------- */
  const sun = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  const moon = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
  function setTheme(t) { document.documentElement.dataset.theme = t; localStorage.setItem('sp_theme', t); $('#theme-btn').innerHTML = t === 'dark' ? sun : moon; }
  setTheme(localStorage.getItem('sp_theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  $('#theme-btn').addEventListener('click', () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));

  /* ---------------- auth ---------------- */
  let mode = 'login';
  $$('[data-tab]').forEach(b => b.addEventListener('click', () => {
    mode = b.dataset.tab;
    $$('[data-tab]').forEach(x => x.setAttribute('aria-selected', String(x === b)));
    $('#auth-submit').textContent = mode === 'login' ? 'Sign in' : 'Create account';
    $('#password').autocomplete = mode === 'login' ? 'current-password' : 'new-password';
    $('#auth-error').hidden = true;
  }));
  $('#auth-form').addEventListener('submit', async e => {
    e.preventDefault();
    const btn = $('#auth-submit'); btn.disabled = true; $('#auth-error').hidden = true;
    try {
      const j = await api('/auth/' + (mode === 'login' ? 'login' : 'register'), 'POST', { email: $('#email').value.trim(), password: $('#password').value });
      setSession(j.token, false); $('#password').value = ''; enterApp();
    } catch (err) { const el = $('#auth-error'); el.textContent = err.message; el.hidden = false; }
    finally { btn.disabled = false; }
  });
  function setSession(token, guest) { S.token = token; S.guest = guest; sessionStorage.setItem('sp_token', token); sessionStorage.setItem('sp_guest', guest ? '1' : '0'); }
  $('#guest-btn').addEventListener('click', async e => {
    const btn = e.currentTarget; btn.disabled = true; $('#auth-error').hidden = true;
    try { const j = await api('/auth/guest', 'POST'); setSession(j.token, true); enterApp(); }
    catch (err) { const el = $('#auth-error'); el.textContent = err.message; el.hidden = false; }
    finally { btn.disabled = false; }
  });
  $('#guest-upgrade').addEventListener('click', () => { logout(); $('[data-tab="register"]').click(); $('#email').focus(); });
  function logout() { S.token = null; S.guest = false; sessionStorage.removeItem('sp_token'); sessionStorage.removeItem('sp_guest'); S.thread = null; stopProgress(); $('#app-view').hidden = true; $('#auth-view').hidden = false; $('#stage-content').innerHTML = ''; }
  $('#logout-btn').addEventListener('click', logout);

  function enterApp() {
    $('#auth-view').hidden = true; $('#app-view').hidden = false;
    $('#guest-banner').hidden = !S.guest; $('#logout-btn').textContent = S.guest ? 'Exit guest mode' : 'Sign out';
    $('#examples').innerHTML = EXAMPLES.map(x => `<button type="button" class="chip" data-ex="${esc(x)}">${esc(x)}</button>`).join('');
    loadProfile();
  }
  $('#examples').addEventListener('click', e => { const b = e.target.closest('[data-ex]'); if (b) { $('#message').value = b.dataset.ex; $('#message').focus(); } });

  /* ---------------- stage helpers ---------------- */
  const stage = () => $('#stage-content');
  function show(html, focus = true) { stage().innerHTML = html; if (focus) $('#main').focus({ preventScroll: true }); stage().scrollIntoView({ behavior: 'smooth', block: 'start' }); }
  function setBusy(on) { $('#plan-btn').disabled = on; $('#message').disabled = on; }

  // Live view of which agent is working, from the server's real graph events.
  const AGENTS = [
    ['understand', 'Concierge', 'Reading your request'], ['load_profile', 'Memory', 'Applying your travel profile'],
    ['scout_destinations', 'Destination Scout', 'Choosing where you could go'], ['flight_worker', 'Flight agent', 'Searching flights'],
    ['hotel_worker', 'Hotel agent', 'Finding places to stay'], ['places_worker', 'Places agent', 'Attractions and weather'],
    ['budget_gate', 'Budget optimizer', 'Fitting your budget'], ['synthesize', 'Itinerary writer', 'Writing your days'],
    ['reviewer', 'Reviewer', 'Checking the plan'], ['judge', 'Judge', 'Scoring quality'], ['media', 'Photo agent', 'Licensed photos'],
  ];
  const ALWAYS = ['flight_worker', 'hotel_worker', 'places_worker', 'synthesize', 'reviewer', 'judge'];
  function startProgress(label = 'Your travel agents are working', runId) {
    const t0 = Date.now(); let events = [], alive = true;
    const render = () => {
      const st = {}; events.forEach(e => { st[e.agent] = e.state; });
      const rows = AGENTS.filter(([id]) => st[id] || ALWAYS.includes(id)).map(([id, name, what]) => {
        const c = st[id] === 'done' ? 'done' : st[id] === 'running' ? 'active' : '';
        return `<li class="${c}"><span class="dot">${c === 'done' ? '✓' : ''}</span><span><b>${esc(name)}</b> <span class="muted">${esc(what)}</span></span></li>`;
      }).join('');
      show(`<section class="card progress"><h3><span>${esc(label)}</span><span class="muted">${Math.round((Date.now() - t0) / 1000)}s</span></h3>
        <ol class="steps">${rows}</ol><p class="muted">Each tick is a real agent finishing its job.</p></section>`, false);
    };
    stopProgress(); render();
    S.timer = setInterval(async () => {
      try { const j = await api('/progress/' + runId); if (j.events.length) events = j.events; } catch { /* keep the last state */ }
      if (alive && S.timer) render();
    }, 1000);
    return () => { alive = false; };
  }
  function stopProgress() { clearInterval(S.timer); S.timer = null; }
  const newRun = () => (crypto.randomUUID ? crypto.randomUUID() : 'run-' + Date.now() + '-' + Math.random().toString(16).slice(2, 10));

  /* ---------------- chat flow ---------------- */
  $('#plan-form').addEventListener('submit', async e => {
    e.preventDefault();
    const msg = $('#message').value.trim(); if (!msg) { $('#message').focus(); return; }
    const run_id = newRun();
    setBusy(true); const done = startProgress(undefined, run_id);
    try { const r = await api('/chat', 'POST', { message: msg, run_id }); done(); stopProgress(); handle(r); }
    catch (err) { done(); stopProgress(); showMessage(err.message, 'bad'); }
    finally { setBusy(false); }
  });
  async function resume(value, label) {
    const run_id = newRun();
    setBusy(true); const done = startProgress(label, run_id);
    try { const r = await api('/resume', 'POST', { thread_id: S.thread, value, run_id }); done(); stopProgress(); handle(r); }
    catch (err) { done(); stopProgress(); showMessage(err.message, 'bad'); }
    finally { setBusy(false); }
  }
  function handle(r) {
    S.thread = r.thread_id;
    if (r.status === 'interrupted') {
      const t = r.interrupt.type;
      return t === 'missing_info' ? renderMissing(r.interrupt) : t === 'budget_choice' ? renderBudgetChoice(r.interrupt) : t === 'destination_choice' ? renderDestinations(r.interrupt) : renderApproval(r.interrupt);
    }
    if (r.status === 'done') { if (!S.guest) loadProfile(); return renderDone(r.answer); }
    const tone = { blocked: 'bad', error: 'bad', aborted: 'warn', out_of_scope: 'warn', rejected: 'ok' }[r.status] || 'warn';
    showMessage(r.answer || 'Something unexpected happened.', tone);
  }
  function showMessage(text, tone = 'warn') { show(`<section class="card"><div class="banner ${tone}" role="alert">${esc(text)}</div><div class="row-end"><button class="btn ghost" id="again">Start over</button></div></section>`); $('#again').addEventListener('click', reset); }
  function reset() { S.thread = null; stage().innerHTML = ''; $('#message').value = ''; $('#message').focus(); }

  /* ---------------- missing-info form ---------------- */
  function control(f, q) {
    if (OPTIONS[f]) return `<div class="seg" role="radiogroup" aria-label="${esc(FIELDS[f].label)}">${OPTIONS[f].map(([v, l], i) => `<input type="radio" name="${f}" id="${f}-${i}" value="${esc(v)}"><label for="${f}-${i}">${esc(l)}</label>`).join('')}</div>`;
    if (f === 'days') return `<input type="number" name="days" min="1" max="60" inputmode="numeric" placeholder="e.g. 5" aria-label="${esc(q)}">`;
    if (f === 'home_airport') return `<input name="home_airport" maxlength="40" placeholder="KHI or Karachi" autocomplete="off" aria-label="${esc(q)}">`;
    return `<input name="${f}" maxlength="60" placeholder="e.g. Pakistan" aria-label="${esc(q)}">`;
  }
  function renderMissing(i) {
    const known = Object.entries(i.known || {}).map(([k, v]) => `<span class="tag you">${esc(FIELDS[k]?.label || k)}: ${esc(pretty(k, v))}</span>`).join('');
    show(`<section class="card"><h2>Just ${i.fields.length === 1 ? 'one thing' : i.fields.length + ' quick things'}</h2>
      <p class="muted">${known ? esc(i.message) : (S.guest ? 'Tell me a little about how you like to travel for this trip.' : "Tell me a little about how you like to travel. I'll remember it, so next time I won't ask again.")}</p>${known ? `<div class="known" aria-label="Already known">${known}</div>` : ''}
      <form id="missing-form" novalidate>${i.fields.map(f => `<div class="field"><div class="q">${esc(i.questions[f])}</div>${control(f, i.questions[f])}</div>`).join('')}
      ${S.guest ? '<p class="muted"><small>Guest mode: these answers are used for this trip only and are not saved.</small></p>' : '<label class="remember"><input type="checkbox" id="remember" checked> Remember my answers for future trips</label>'}
      <p id="mf-err" class="error" role="alert" hidden></p>
      <div class="row-end"><button class="btn ghost" type="button" id="mf-cancel">Cancel</button><button class="btn primary" type="submit">Continue</button></div></form></section>`);
    $('#mf-cancel').addEventListener('click', reset);
    $('#missing-form').addEventListener('submit', e => {
      e.preventDefault();
      const answers = {};
      i.fields.forEach(f => { const el = OPTIONS[f] ? $(`input[name="${f}"]:checked`) : $(`[name="${f}"]`); if (el && el.value.trim()) answers[f] = el.value.trim(); });
      if (Object.keys(answers).length !== i.fields.length) { const er = $('#mf-err'); er.textContent = 'Please answer each question to continue.'; er.hidden = false; return; }
      resume({ answers, remember: S.guest ? false : $('#remember').checked }, 'Building your plan');
    });
    const first = $('#missing-form input'); if (first) first.focus({ preventScroll: true });
  }

  /* ---------------- markdown (escape first, then format) ---------------- */
  function inline(t) {
    return t.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[\s(])_(.+?)_(?=[\s).,:;]|$)/g, '$1<em>$2</em>')
      .replace(/\((https:\/\/[^\s)<>]+)\)/g, '(<a href="$1" target="_blank" rel="noopener noreferrer">source</a>)')
      .replace(/(^|\s)(https:\/\/[^\s<>)]+)/g, '$1<a href="$2" target="_blank" rel="noopener noreferrer">link</a>')
      .replace(/<strong>←\s*selected<\/strong>/, '<span class="sel">✓ selected</span>');
  }
  function mdBlocks(lines) {
    let out = '', list = false;
    const close = () => { if (list) { out += '</ul>'; list = false; } };
    for (const raw of lines) {
      const l = raw.trimEnd();
      if (!l.trim()) { close(); continue; }
      let m;
      if ((m = l.match(/^#{3,4}\s+(.*)/))) { close(); out += `<h4>${inline(m[1])}</h4>`; }
      else if ((m = l.match(/^\s*[-*]\s+(.*)/))) { if (!list) { out += '<ul>'; list = true; } out += `<li>${inline(m[1])}</li>`; }
      else if ((m = l.match(/^\s*\d+\.\s+(.*)/))) { if (!list) { out += '<ul>'; list = true; } out += `<li>${inline(m[1])}</li>`; }
      else if (/^-{3,}$/.test(l.trim())) { close(); }
      else { close(); out += `<p>${inline(l.replace(/^#{1,6}\s+/, ''))}</p>`; }
    }
    close(); return out;
  }
  const SECTION_ICON = { Flights: '✈️', Hotels: '🏨', Destination: '📍', 'Budget (USD)': '💰', Itinerary: '🗓️', Notes: 'ℹ️' };

  function renderPlan(md, extra = {}) {
    const lines = esc(md).split('\n');
    const title = (lines.find(l => /^# /.test(l)) || '# Your trip').slice(2);
    const persona = lines.find(l => /^_Personalised using:/.test(l));
    const secs = []; let cur = null;
    for (const l of lines) {
      if (/^## /.test(l)) { cur = { name: l.slice(3).trim(), body: [] }; secs.push(cur); }
      else if (cur) cur.body.push(l);
    }
    const foot = secs.length ? (() => { const last = secs[secs.length - 1]; const i = last.body.findIndex(l => /^_Prices are/.test(l)); return i >= 0 ? last.body.splice(i).join(' ').replace(/^_|_$/g, '') : ''; })() : '';
    let chips = '';
    if (persona) {
      const rx = /([a-z ]+): \*\*(.+?)\*\* \((.+?)\)/gi; let m;
      while ((m = rx.exec(persona))) { const cls = /profile/.test(m[3]) ? 'you' : /past/.test(m[3]) ? 'learned' : 'request'; const tip = /profile/.test(m[3]) ? 'From your profile' : /past/.test(m[3]) ? 'Learned from your past trips' : 'From this request'; chips += `<span class="tag ${cls}" title="${tip}">${m[1].trim()}: ${m[2]}</span>`; }
    }
    const q = extra.quality;
    const badges = [
      q ? `<span class="badge ${q.passed ? 'ok' : 'warn'}">Quality ${Number(q.overall).toFixed(1)}/10 ${q.passed ? '✓' : '· review carefully'}</span>` : '',
      extra.budget_warning ? '<span class="badge bad">Over budget</span>' : '',
    ].join('');
    return `<article class="card plan" id="plan">
      <div class="plan-head"><div><h2>${title}</h2><div class="badges">${badges}</div></div>
        <button class="btn ghost sm no-print" id="print-btn">Print / PDF</button></div>
      ${chips ? `<div class="persona" aria-label="Personalised using">${chips}</div>` : ''}
      ${secs.map(s => `<section class="plan-sec" data-sec="${esc(s.name)}"><h3><span aria-hidden="true">${SECTION_ICON[s.name] || '•'}</span>${esc(s.name.replace(' (USD)', ''))}</h3>${mdBlocks(s.body)}</section>`).join('')}
      ${foot ? `<p class="muted"><small>${foot}</small></p>` : ''}</article>`;
  }
  function decoratePlan(budget) {
    $('#print-btn')?.addEventListener('click', () => window.print());
    const sec = $('[data-sec^="Budget"]');
    if (!sec || !budget || !budget.total_usd) return;
    const parts = [['Flights', budget.flights_usd, 'c1'], ['Hotels', budget.hotels_usd, 'c2'], ['Daily spend', budget.daily_spend_usd, 'c3']];
    const bar = document.createElement('div');
    bar.innerHTML = `<div class="budget-bar" role="img" aria-label="Budget split">${parts.map(([n, v, c]) => `<span class="${c}" data-w="${(v / budget.total_usd * 100).toFixed(1)}"></span>`).join('')}</div>
      <div class="legend">${parts.map(([n, v, c]) => `<span><i class="${c}"></i>${n} $${Math.round(v).toLocaleString()}</span>`).join('')}</div>`;
    $$('[data-w]', bar).forEach(el => { el.style.width = el.dataset.w + '%'; });   // CSSOM: allowed under strict CSP
    sec.querySelector('h3').after(bar);
  }

  /* ---------------- rich plan (structured data + licensed photos) ---------------- */
  const safeUrl = u => (typeof u === 'string' && u.startsWith('https://')) ? u : '#';
  const money = v => (v == null ? 'n/a' : '$' + Math.round(v).toLocaleString());
  const stars = n => n ? '★'.repeat(n) + '<span class="off">' + '★'.repeat(5 - n) + '</span>' : '';
  function credit(im) {
    const a = (u, t) => `<a href="${esc(safeUrl(u))}" target="_blank" rel="noopener noreferrer">${esc(t)}</a>`;
    const lic = im.license ? ` &middot; ${a(im.license_url || im.page_url, im.license)}` : '';
    return `<figcaption>Photo: ${a(im.credit_url, im.credit)}${lic} &middot; ${a(im.provider_url, im.provider)}</figcaption>`;
  }
  function figure(im, cls = '') {
    if (!im || safeUrl(im.url) === '#') return '';
    return `<figure class="media ${cls}"><img src="${esc(im.url)}" alt="${esc(im.alt || '')}" loading="lazy" decoding="async" referrerpolicy="no-referrer">${credit(im)}</figure>`;
  }
  function persona(items) {
    const tip = { request: 'From this request', explicit: 'From your profile', inferred: 'Learned from your past trips', budget: 'Adjusted to fit your budget' };
    const cls = { request: 'request', explicit: 'you', inferred: 'learned', budget: 'budget' };
    return items.map(p => `<span class="tag ${cls[p.source] || ''}" title="${tip[p.source] || ''}">${esc((FIELDS[p.field]?.label || p.field))}: ${esc(pretty(p.field, p.value))}</span>`).join('');
  }
  function dayCard(d) {
    const rows = [['☀️', 'Morning', d.morning], ['🌤️', 'Afternoon', d.afternoon], ['🌙', 'Evening', d.evening], ['🍽️', 'Meals', d.meals], ['🚗', 'Getting around', d.transport]]
      .filter(r => r[2]).map(([ic, k, v]) => `<div class="slot"><span class="slot-k"><span aria-hidden="true">${ic}</span> ${k}</span><p>${esc(v)}</p></div>`).join('');
    return `<article class="day"><div class="day-media ${d.image ? '' : 'ph'}">${d.image ? figure(d.image) : ''}<span class="day-badge">Day ${esc(d.day)}</span></div>
      <div class="day-body"><h4>${esc(d.title)}</h4><p class="hl"><span aria-hidden="true">📍</span> ${esc(d.highlight)}</p>${rows}</div></article>`;
  }
  function renderRich(d, extra = {}) {
    const q = extra.quality, b = d.budget || {};
    const fit = d.budget_fit, cap = b.cap_usd, diff = cap ? cap - (b.total_usd || 0) : 0;
    const fitBadge = fit && fit.status === 'over_accepted' ? `<span class="badge warn">${money(fit.over_by)} over budget (your choice)</span>`
      : fit && cap && b.total_usd && diff >= 0 ? `<span class="badge ok">Within your ${money(cap)} budget ✓</span>` : '';
    const meter = cap && b.total_usd ? `<div class="meter ${diff < 0 ? 'over' : ''}"><div class="meter-track" role="img" aria-label="Estimated total compared with your budget"><div class="meter-fill" data-w="${Math.min(100, b.total_usd / cap * 100).toFixed(1)}"></div></div>
      <div class="meter-label"><span>Your budget ${money(cap)}</span><b>${diff >= 0 ? money(diff) + ' to spare' : money(-diff) + ' over'}</b></div></div>` : '';
    const changes = fit && fit.status !== 'within' && (fit.changes || []).length ? `<div class="fit-box"><b>${fit.status === 'over_accepted' ? 'What you chose' : 'How I fitted your budget'}</b><ul>${fit.changes.map(c => `<li>${esc(c)}</li>`).join('')}</ul></div>` : '';
    const badges = [q ? `<span class="badge ${q.passed ? 'ok' : 'warn'}">Quality ${Number(q.overall).toFixed(1)}/10 ${q.passed ? '✓' : '· review carefully'}</span>` : '',
      extra.budget_warning ? '<span class="badge bad">Over budget</span>' : '', fitBadge].join('');
    const meta = [d.route, d.depart_date ? 'Departing ' + d.depart_date : '', d.travelers > 1 ? d.travelers + ' travellers' : '1 traveller'].filter(Boolean).map(esc).join(' · ');
    const flights = (d.flights || []).map(f => `<div class="mini"><div><b>${esc(f.airline)} ${esc(f.flight_number || '')}</b><small>${esc(f.origin)} → ${esc(f.destination)} · ${esc(String(f.cabin).replace('_', ' '))}${f.depart ? ' · ' + esc(String(f.depart).slice(0, 16).replace('T', ' ')) : ''}</small></div>
      <div class="price">${f.price_usd != null ? money(f.price_usd) : 'price n/a'}${f.source === 'estimate' ? '<small>estimate</small>' : f.source === 'serpapi' ? `<small>live · ${f.round_trip ? 'round trip' : 'one way'}</small>` : ''}</div></div>`).join('');
    const hotels = (d.hotels || []).map(h => `<div class="mini hotel ${h.selected ? 'sel' : ''}"><div><b>${esc(h.name)}</b><small class="stars" aria-label="${h.stars || 0} stars">${stars(h.stars)}</small>${h.url ? `<small><a href="${esc(safeUrl(h.url))}" target="_blank" rel="noopener noreferrer">View source</a></small>` : ''}</div>
      <div class="price">${h.price_per_night_usd ? money(h.price_per_night_usd) + '<small>/night' + (h.source === 'estimate' ? ' · estimate' : h.source === 'serpapi' ? ' · live' : '') + '</small>' : '<small>price n/a</small>'}${h.selected ? '<span class="sel-tag">✓ Selected</span>' : ''}</div></div>`).join('');
    const pl = d.places || {};
    const dest = (pl.places?.length || pl.weather_note || d.current_weather) ? `<section class="plan-sec"><h3><span aria-hidden="true">📍</span>Destination</h3>
      ${pl.places?.length ? `<div class="chips">${pl.places.map(p => `<span class="chip static">${esc(p)}</span>`).join('')}</div>` : ''}
      ${pl.weather_note ? `<p><b>Season:</b> ${esc(pl.weather_note)}</p>` : ''}${d.current_weather ? `<p><b>Right now (live):</b> ${esc(d.current_weather.temp_c)}°C, ${esc(d.current_weather.description)}</p>` : ''}</section>` : '';
    const gallery = (d.gallery || []).length ? `<section class="plan-sec"><h3><span aria-hidden="true">📸</span>Glimpses of the destination</h3><div class="gallery">${d.gallery.map(g => figure(g)).join('')}</div><p class="muted"><small>Illustrative photos of the places mentioned, not of specific hotels.</small></p></section>` : '';
    const parts = [['Flights', b.flights_usd, 'c1'], ['Hotels', b.hotels_usd, 'c2'], ['Daily spend', b.daily_spend_usd, 'c3']];
    const budget = b.total_usd ? `<section class="plan-sec"><h3><span aria-hidden="true">💰</span>Budget</h3><div class="budget-bar" role="img" aria-label="Budget split">${parts.map(([n, v, c]) => `<span class="${c}" data-w="${(v / b.total_usd * 100).toFixed(1)}"></span>`).join('')}</div>
      <div class="legend">${parts.map(([n, v, c]) => `<span><i class="${c}"></i>${n} ${money(v)}</span>`).join('')}</div>
      <p class="total">Estimated total <b>${money(b.total_usd)}</b>${b.estimated_parts?.length ? `<small> · estimated: ${esc(b.estimated_parts.join(', '))}</small>` : ''}</p>${meter}${changes}</section>` : '';
    const hero = d.hero && safeUrl(d.hero.url) !== '#';
    return `<article class="card plan rich" id="plan">
      <header class="hero ${hero ? '' : 'no-img'}">${hero ? `<img src="${esc(d.hero.url)}" alt="${esc(d.hero.alt || d.destination)}" decoding="async" referrerpolicy="no-referrer">` : ''}<div class="hero-shade"></div>
        <div class="hero-body"><h2>${esc(d.title)}</h2><p>${meta}</p><div class="badges">${badges}</div></div>${hero ? `<div class="hero-credit">${credit(d.hero).replace('figcaption', 'span')}</div>` : ''}
        <button class="btn ghost sm no-print hero-print" id="print-btn">Print / PDF</button></header>
      <div class="persona" aria-label="Personalised using">${persona(d.persona || [])}</div>
      <div class="stats"><div><small>Duration</small><b>${esc(d.days_count)} days</b></div><div><small>Travellers</small><b>${esc(d.travelers)}</b></div>
        <div><small>Est. total</small><b>${money(b.total_usd)}</b></div><div><small>Per person</small><b>${b.total_usd ? money(b.total_usd / (d.travelers || 1)) : 'n/a'}</b></div></div>
      ${flights ? `<section class="plan-sec"><h3><span aria-hidden="true">✈️</span>Flights</h3><div class="minis">${flights}</div></section>` : ''}
      ${hotels ? `<section class="plan-sec"><h3><span aria-hidden="true">🏨</span>Where you'll stay</h3><div class="minis">${hotels}</div></section>` : ''}
      ${dest}${gallery}${budget}
      <section class="plan-sec"><h3><span aria-hidden="true">🗓️</span>Day by day</h3><div class="days">${(d.itinerary_days || []).map(dayCard).join('')}</div></section>
      ${(d.tips || []).length ? `<section class="plan-sec"><h3><span aria-hidden="true">💡</span>Good to know</h3><ul>${d.tips.map(t => `<li>${esc(t)}</li>`).join('')}</ul></section>` : ''}
      ${(d.warnings || []).length ? `<section class="plan-sec"><h3><span aria-hidden="true">ℹ️</span>Notes</h3><ul>${d.warnings.map(t => `<li>${esc(t)}</li>`).join('')}</ul></section>` : ''}
      <p class="muted fine"><small>${esc(d.disclaimer)}${(d.credits || []).length ? ` Photos are illustrative and openly licensed (via ${d.credits.map(c => `<a href="${esc(safeUrl(c.provider_url))}" target="_blank" rel="noopener noreferrer">${esc(c.provider)}</a>`).join(', ')}); credit and licence are shown on each photo.` : ''}</small></p></article>`;
  }
  function applyWidths() { $$('[data-w]').forEach(el => { el.style.width = el.dataset.w + '%'; }); }   // CSSOM: allowed under strict CSP

  /* ---------------- destination choice (HITL) ---------------- */
  function renderDestinations(i) {
    const opt = (o, k) => `<div class="choice"><input type="radio" name="dc" id="dc-${k}" value="${esc(o.id)}" ${k === 0 ? 'checked' : ''}>
      <label for="dc-${k}"><div class="c-top"><span>${esc(o.name)}</span><span class="muted">${esc(o.best_months ? 'Best ' + o.best_months : '')}</span></div>
        <div class="c-sub">Arrive in ${esc(o.gateway_city)}</div><div>${esc(o.why)}</div></label></div>`;
    show(`<section class="card"><h2>Where should we go?</h2><p class="muted">${esc(i.message)}</p>
      <form id="dc-form"><div class="choices" role="radiogroup" aria-label="Destination ideas">${i.options.map(opt).join('')}</div>
      <label for="dc-other">Or name a city or country yourself</label><input id="dc-other" maxlength="60" placeholder="optional">
      <p class="muted"><small>Rough cost for ${esc(i.days)} days in your style: about ${money(i.estimate_usd)} (a general estimate, not specific to a country)${i.cap_usd ? `; your budget is ${money(i.cap_usd)}` : ''}.</small></p>
      <div class="row-end"><button class="btn ghost" type="button" id="dc-cancel">Cancel</button><button class="btn primary" type="submit">Plan this one</button></div></form></section>`);
    $('#dc-cancel').addEventListener('click', reset);
    $('#dc-form').addEventListener('submit', e => { e.preventDefault(); resume({ choice: $('input[name="dc"]:checked').value, other: $('#dc-other').value.trim() }, 'Planning your trip'); });
    $('#dc-0').focus({ preventScroll: true });
  }

  /* ---------------- budget choice (HITL) ---------------- */
  function renderBudgetChoice(i) {
    const opt = (o, k) => `<div class="choice"><input type="radio" name="bc" id="bc-${k}" value="${esc(o.id)}" ${k === 0 ? 'checked' : ''}>
      <label for="bc-${k}"><div class="c-top"><span>${esc(o.label)}</span><span>${money(o.total_usd)}</span></div>
        <div class="c-sub">${o.within_budget ? '<span class="badge ok">Within your budget</span>' : `<span class="badge warn">${money(o.over_by_usd)} over your budget</span>`} · ${esc(o.days)} ${o.days === 1 ? 'day' : 'days'}</div>
        ${(o.changes || []).length ? `<ul>${o.changes.map(c => `<li>${esc(c)}</li>`).join('')}</ul>` : ''}</label></div>`;
    show(`<section class="card"><h2>Let's make it work for your budget</h2><p class="muted">${esc(i.message)}</p>
      <form id="bc-form"><div class="choices" role="radiogroup" aria-label="Budget options">${i.options.map(opt).join('')}</div>
      <div class="row-end"><button class="btn ghost" type="button" id="bc-cancel">Cancel</button><button class="btn primary" type="submit">Continue with this option</button></div></form></section>`);
    $('#bc-cancel').addEventListener('click', reset);
    $('#bc-form').addEventListener('submit', e => { e.preventDefault(); resume({ choice: $('input[name="bc"]:checked').value }, 'Building your plan'); });
    $('#bc-0').focus({ preventScroll: true });
  }

  /* ---------------- approval ---------------- */
  function renderApproval(i) {
    const conflicts = (i.conflicts || []).map(c => `<div class="banner warn">You asked for <b>${esc(pretty(c.field, c.requested))}</b> this time, but your ${esc(c.stored_source === 'inferred' ? 'learned' : 'saved')} preference is <b>${esc(pretty(c.field, c.stored))}</b>. I used your request for this trip only.</div>`).join('');
    show(`${i.note ? `<div class="banner warn" role="alert">${esc(i.note)}</div>` : ''}${conflicts}${i.low_quality ? `<div class="banner bad" role="alert"><b>This plan did not pass our checks.</b> Please don\'t rely on it yet: use “Request changes” or discard it.${(i.problems || []).length ? `<ul>${i.problems.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</div>` : ''}${i.budget_warning ? '<div class="banner bad">This plan is more than 10% over your budget. Approve it, or ask for a cheaper version.</div>' : ''}
      ${i.data ? renderRich(i.data, i) : renderPlan(i.plan, i)}
      <section class="card no-print"><h3>Happy with this plan?</h3><p class="muted">${S.guest ? "You're in guest mode, so nothing is saved. Create an account to keep your preferences and trips." : "Approving saves it to your history so future plans get better."} ${esc(S.brand.company)} confirms final prices and availability.</p>
        <div class="row-end">${waLink(i.plan)}<button class="btn ghost" id="reject">Discard</button><button class="btn ghost" id="edit-toggle">Request changes</button><button class="btn primary" id="approve">${i.low_quality ? 'Use it anyway' : S.guest ? 'Looks good' : 'Approve &amp; save'}</button></div>
        <div class="change-box" id="change-box" hidden><label for="change-text">What should change?</label>
          <textarea id="change-text" rows="2" maxlength="400" placeholder="e.g. cheaper hotels, more food spots, fewer travel days"></textarea>
          <div class="row-end"><button class="btn primary" id="send-change">Revise plan</button></div></div></section>`);
    S.lastData = i.data || null; applyWidths(); decoratePlan(i.data ? null : i.budget);
    $('#approve').addEventListener('click', () => resume({ decision: 'approve' }, 'Saving your trip'));
    $('#reject').addEventListener('click', () => resume({ decision: 'reject' }, 'Discarding'));
    $('#edit-toggle').addEventListener('click', () => { const b = $('#change-box'); b.hidden = !b.hidden; if (!b.hidden) $('#change-text').focus(); });
    $('#send-change').addEventListener('click', () => { const t = $('#change-text').value.trim(); if (!t) { $('#change-text').focus(); return; } resume({ decision: 'edit', feedback: t }, 'Revising your plan'); });
  }
  function renderDone(answer) {
    show(`<div class="banner ok" role="status">${S.guest ? 'All set. This plan was not saved (guest mode); print or copy it if you want to keep it.' : 'Saved. This trip now helps me personalise your next one.'}</div>${S.lastData ? renderRich(S.lastData, {}) : renderPlan(answer)}
      <div class="row-end no-print">${waLink(answer)}<button class="btn primary" id="new-trip">Plan another trip</button></div>`);
    applyWidths(); decoratePlan(null); $('#new-trip').addEventListener('click', reset); if (!S.guest) toast('Trip saved to your history');
  }

  /* ---------------- profile sidebar ---------------- */
  async function loadProfile() {
    if (S.guest) {
      $('#profile-card').innerHTML = `<div class="guest-card"><h3>Guest mode</h3><p class="muted">I don't keep a profile for guests, so I'll ask for your hotel class, budget, season, cabin and airport each time.</p>
        <p class="muted">With a free account I remember them (and learn from the trips you approve), so next time you just type the destination.</p><button class="btn primary sm" id="side-upgrade" type="button">Create a free account</button></div>`;
      $('#trips-card').innerHTML = ''; $('#trips-card').hidden = true;
      $('#side-upgrade').addEventListener('click', () => $('#guest-upgrade').click());
      return;
    }
    $('#trips-card').hidden = false;
    try {
      const p = await api('/profile');
      const prefs = p.preferences;
      $('#profile-card').innerHTML = `<div class="row-between"><h3>What I know about you</h3><button class="btn ghost sm" id="edit-prof">Edit</button></div>
        <p class="muted"><small>Anything I know, I won't ask again. Forget anything, any time.</small></p>
        <ul class="kv">${Object.keys(FIELDS).map(f => { const x = prefs[f]; return x
          ? `<li><span class="k">${FIELDS[f].label}</span><span class="v">${esc(pretty(f, x.value))}</span><span class="acts"><span class="tag ${x.source === 'explicit' ? 'you' : 'learned'}" title="${x.source === 'explicit' ? 'You told me' : 'Learned from ' + x.evidence + ' trips'}">${x.source === 'explicit' ? 'You set' : 'Learned ' + Math.round(x.confidence * 100) + '%'}</span><button class="btn ghost sm" data-forget="${f}" aria-label="Forget ${FIELDS[f].label}">Forget</button></span></li>`
          : `<li><span class="k">${FIELDS[f].label}</span><span class="v none">Not set. I'll ask when needed</span></li>`; }).join('')}</ul>
        <div class="row-end"><button class="btn ghost sm" id="wipe">Delete all my data</button></div>`;
      $('#trips-card').innerHTML = `<h3>Recent trips</h3>` + (p.trips.length ? p.trips.slice(0, 6).map(t => `<div class="trip"><div><b>${esc(t.destination || 'Trip')}</b><small>${esc(t.days)} days · ${esc(t.hotel_stars || '?')}★ · ${esc(t.season || '')}</small></div><small>${t.total_usd ? '$' + Math.round(t.total_usd).toLocaleString() : ''}</small></div>`).join('') : '<p class="empty">No trips yet. Approved plans appear here and teach me your taste.</p>');
      $$('[data-forget]').forEach(b => b.addEventListener('click', async () => { await api('/profile/' + b.dataset.forget, 'DELETE'); toast('Forgotten'); loadProfile(); }));
      $('#wipe').addEventListener('click', () => confirmDialog('Delete all my data?', 'This removes your saved preferences and trip history permanently.', async () => { await api('/profile', 'DELETE'); toast('All data deleted'); loadProfile(); }));
      $('#edit-prof').addEventListener('click', () => editProfile(prefs));
    } catch (err) { if (S.token) toast(err.message); }
  }
  function editProfile(prefs) {
    const sel = (f, cur) => `<label for="e-${f}">${FIELDS[f].label}</label><select id="e-${f}"><option value="">Not set</option>${OPTIONS[f].map(([v, l]) => `<option value="${esc(v)}" ${String(cur) === String(v) ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
    $('#profile-card').innerHTML = `<h3>Edit your profile</h3><form class="edit-grid" id="prof-form">
      <label for="e-home">Home airport</label><input id="e-home" maxlength="3" placeholder="e.g. KHI" value="${esc(prefs.home_airport?.value || '')}">
      ${['hotel_stars', 'budget_level', 'season', 'cabin'].map(f => sel(f, prefs[f]?.value)).join('')}
      <div class="row-end"><button type="button" class="btn ghost" id="pf-cancel">Cancel</button><button class="btn primary" type="submit">Save</button></div></form>`;
    $('#pf-cancel').addEventListener('click', loadProfile);
    $('#prof-form').addEventListener('submit', async e => {
      e.preventDefault();
      const body = {}; const h = $('#e-home').value.trim().toUpperCase(); if (h) body.home_airport = h;
      ['hotel_stars', 'budget_level', 'season', 'cabin'].forEach(f => { const v = $('#e-' + f).value; if (v) body[f] = f === 'hotel_stars' ? Number(v) : v; });
      try { await api('/profile', 'PUT', body); toast('Profile saved'); } catch (err) { toast(err.message); }
      loadProfile();
    });
  }
  function confirmDialog(title, text, onOk) {
    const d = $('#confirm'); $('#confirm-title').textContent = title; $('#confirm-text').textContent = text;
    d.onclose = () => { if (d.returnValue === 'ok') onOk(); d.returnValue = ''; }; d.showModal();
  }

  /* ---------------- boot ---------------- */
  document.addEventListener('error', e => { if (e.target.tagName === 'IMG') { const m = e.target.closest('.media, .hero'); e.target.remove(); m?.classList.add('no-img'); } }, true);
  loadBrand(); if (S.token) enterApp(); else $('#auth-view').hidden = false;
})();
