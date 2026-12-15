/* Sashova tool workspace: select files -> options -> upload -> progress -> download. */
(() => {
  const { $, $$, BOOT, toast, api, fmtBytes, fmtTime, escapeHtml, pushAd } = window.NT;
  const tool = BOOT.tool;
  const root = $('#tool-app');
  if (!tool || !root) return;

  const I = (d, s = 20) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const ICON = {
    upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    file: '<path d="M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    left: '<path d="M15 6l-6 6 6 6"/>',
    right: '<path d="M9 6l6 6-6 6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    download: '<path d="M12 4v12M7 11l5 5 5-5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    alert: '<path d="M12 8v5M12 16.5v.5"/><circle cx="12" cy="12" r="9"/>',
  };

  const plan = BOOT.plan || {};
  const available = !BOOT.capabilities || BOOT.capabilities.available !== false;
  const isVideo = tool.kind === 'video';
  const maxMb = isVideo ? plan.max_video_mb : plan.max_file_mb;
  const premium = !!((BOOT.user && BOOT.user.premium) || BOOT.inhouse);
  const fields = (tool.fields || []).filter(f => !(f.privateOnly && !(BOOT.features || {}).html_url));
  const textFields = fields.filter(f => f.type === 'textarea');
  const optionFields = tool.input === 'text' ? fields.filter(f => f.type !== 'textarea') : fields;

  let files = [];
  let dual = { left: null, right: null };
  const dualPw = { left: '', right: '' };
  const values = {};          // remembers option values between re-renders
  let busy = false;

  const kindWord = { pdf: 'PDF', office: 'document', image: 'image', video: 'video', any: 'file' }[tool.kind] || 'file';
  const what = tool.multiple ? `${kindWord} files` : `${kindWord} file`;
  const sizeText = mb => (mb >= 1024 && mb % 1024 === 0 ? `${mb / 1024} GB` : `${mb} MB`);
  const limitNote = () => `Up to ${sizeText(maxMb)} per file${tool.multiple ? `, ${plan.max_files} files at once` : ''}${premium ? '' : ' on the free plan'}.`;

  function extClass(name) {
    const ext = (name.split('.').pop() || '').toLowerCase();
    if (['doc', 'docx', 'rtf', 'odt'].includes(ext)) return ['DOC', 'e-doc'];
    if (['xls', 'xlsx', 'csv', 'ods'].includes(ext)) return ['XLS', 'e-xls'];
    if (['ppt', 'pptx', 'odp'].includes(ext)) return ['PPT', 'e-doc'];
    if (['jpg', 'jpeg', 'png', 'webp', 'bmp', 'gif'].includes(ext)) return [ext.toUpperCase().slice(0, 4), 'e-img'];
    if (['mp4', 'mov', 'mkv', 'avi', 'webm', 'm4v'].includes(ext)) return [ext.toUpperCase(), 'e-vid'];
    return [ext ? ext.toUpperCase().slice(0, 4) : 'FILE', ''];
  }

  // ------------------------------------------------------------------ fields
  function remember() {
    $$('[name]', root).forEach(el => {
      if (el.type === 'file' || el.classList.contains('pw')) return;
      if (el.type === 'radio') { if (el.checked) values[el.name] = el.value; return; }
      values[el.name] = el.value;
    });
  }
  const valueOf = f => (values[f.name] !== undefined ? values[f.name] : (f.default ?? ''));

  function fieldHtml(f) {
    const id = `f_${f.name}`;
    const req = f.required ? ' required' : '';
    const val = valueOf(f);
    if (f.type === 'hidden') return `<input type="hidden" name="${f.name}" value="${escapeHtml(val)}">`;
    if (f.type === 'cards') {
      const opts = f.options.map(o => `<label class="choice"><input type="radio" name="${f.name}" value="${escapeHtml(o.value)}"${String(o.value) === String(val) ? ' checked' : ''}><b>${escapeHtml(o.label)}</b><span>${escapeHtml(o.hint || '')}</span></label>`).join('');
      return `<div><div class="cards-label" id="lbl_${f.name}">${escapeHtml(f.label)}</div><div class="cards" role="radiogroup" aria-labelledby="lbl_${f.name}">${opts}</div></div>`;
    }
    let control;
    if (f.type === 'select') {
      control = `<select id="${id}" name="${f.name}">${f.options.map(o => `<option value="${escapeHtml(o.value)}"${String(o.value) === String(val) ? ' selected' : ''}>${escapeHtml(o.label)}</option>`).join('')}</select>`;
    } else if (f.type === 'textarea') {
      control = `<textarea id="${id}" name="${f.name}" rows="${f.rows || 5}" placeholder="${escapeHtml(f.placeholder || '')}"${req}>${escapeHtml(val)}</textarea>`;
    } else {
      const type = f.type === 'password' ? 'password' : f.type === 'number' ? 'number' : 'text';
      const extra = ['min', 'max', 'step'].filter(k => f[k] != null).map(k => ` ${k}="${f[k]}"`).join('');
      const ac = f.type === 'password' ? ' autocomplete="off"' : '';
      control = `<input id="${id}" name="${f.name}" type="${type}" value="${escapeHtml(val)}" placeholder="${escapeHtml(f.placeholder || '')}"${extra}${req}${ac}>`;
    }
    return `<label class="field" for="${id}">${escapeHtml(f.label)}${control}${f.help ? `<small>${escapeHtml(f.help)}</small>` : ''}</label>`;
  }

  function collect(fd) {
    for (const f of fields) {
      if (f.type === 'cards') {
        const c = $(`input[name="${f.name}"]:checked`, root);
        fd.append(f.name, c ? c.value : (f.default ?? ''));
        continue;
      }
      const el = $(`[name="${f.name}"]`, root);
      if (!el) continue;
      if (f.required && !String(el.value).trim()) { el.focus(); throw new Error(`Enter ${f.label.toLowerCase()} first.`); }
      fd.append(f.name, el.value);
    }
  }

  function sidePane() {
    const shown = optionFields.filter(f => f.type !== 'hidden');
    const hidden = optionFields.filter(f => f.type === 'hidden').map(fieldHtml).join('');
    const body = shown.length ? `<div class="fields">${shown.map(fieldHtml).join('')}</div>` : '<p class="muted">No settings needed. Just press the button.</p>';
    return `<aside class="side-pane">
        <div class="side-body"><h3>${escapeHtml(tool.name)}</h3>${body}${hidden}</div>
        <div class="side-foot"><button class="btn ${tool.danger ? 'danger' : 'primary'} huge" id="runBtn" type="button" ${available ? '' : 'disabled'}>${escapeHtml(tool.action || 'Start')}</button></div>
      </aside>`;
  }

  // ------------------------------------------------------------------ screens
  function dropHtml() {
    return `<label class="drop" id="drop">
        <input id="fileInput" type="file" accept="${escapeHtml(tool.accept || '')}" ${tool.multiple ? 'multiple' : ''} hidden ${available ? '' : 'disabled'}>
        <span class="drop-art" aria-hidden="true"><span class="d d1"></span><span class="d d2">${I(ICON.upload, 26)}</span></span>
        <h2>Select ${what}</h2>
        <p class="drop-or">or drop ${tool.multiple ? 'them' : 'it'} here</p>
        <span class="btn primary huge">${I(ICON.upload)} Select ${what}</span>
        <p class="drop-note">${limitNote()} Files are deleted after ${BOOT.retention_minutes} minutes.</p>
      </label>`;
  }

  function filesHtml() {
    const total = files.reduce((n, f) => n + f.size, 0);
    const ordered = tool.reorder && files.length > 1;
    const cards = files.map((f, i) => {
      const [ext, cls] = extClass(f.name);
      return `<div class="fcard">
          ${ordered ? `<span class="pos">${i + 1}</span>` : ''}
          <div class="tools">
            ${ordered ? `<button class="icon-btn" type="button" data-up="${i}" aria-label="Move ${escapeHtml(f.name)} earlier" ${i === 0 ? 'disabled' : ''}>${I(ICON.left, 14)}</button><button class="icon-btn" type="button" data-down="${i}" aria-label="Move ${escapeHtml(f.name)} later" ${i === files.length - 1 ? 'disabled' : ''}>${I(ICON.right, 14)}</button>` : ''}
            <button class="icon-btn" type="button" data-remove="${i}" aria-label="Remove ${escapeHtml(f.name)}">${I(ICON.x, 14)}</button>
          </div>
          <div class="fthumb">${I(ICON.file, 34)}<span class="ext ${cls}">${ext}</span></div>
          <div><div class="fname" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</div><div class="fsize">${fmtBytes(f.size)}</div></div>
        </div>`;
    }).join('');
    const add = tool.multiple ? `<label class="add-card">${I(ICON.plus, 26)}<span>Add files</span><input id="moreInput" type="file" accept="${escapeHtml(tool.accept || '')}" multiple hidden></label>` : '';
    return `<div class="work">
        <div class="files-pane" id="drop">
          <div class="files-head"><b>${files.length} file${files.length === 1 ? '' : 's'}, ${fmtBytes(total)}</b>
            <button class="link-btn" id="clearBtn" type="button">${tool.multiple ? 'Remove all' : 'Choose another file'}</button></div>
          ${ordered ? '<p class="muted small">The result follows this order. Use the arrows to change it.</p>' : ''}
          <div class="file-grid">${cards}${add}</div>
        </div>
        ${sidePane()}
      </div>`;
  }

  function textHtml() {
    return `<div class="text-work">
        <div class="text-pane">${textFields.map(f => `<label for="f_${f.name}">${escapeHtml(f.label)}<textarea id="f_${f.name}" name="${f.name}" placeholder="${escapeHtml(f.placeholder || '')}">${escapeHtml(valueOf(f))}</textarea></label>`).join('')}</div>
        ${sidePane()}
      </div>`;
  }

  function dualHtml() {
    return `<div class="dual">${['left', 'right'].map((side, i) => {
        const f = dual[side];
        return `<label class="drop" data-side="${side}">
            <input type="file" accept=".pdf,application/pdf" hidden data-side-input="${side}">
            <span class="drop-art" aria-hidden="true"><span class="d d1"></span><span class="d d2">${f ? I(ICON.check, 26) : `<b>${i + 1}</b>`}</span></span>
            <h2>${i === 0 ? 'First' : 'Second'} PDF</h2>
            <p class="drop-or">${f ? `${escapeHtml(f.name)}, ${fmtBytes(f.size)}` : 'Select or drop a PDF'}</p>
            <span class="btn ${f ? 'ghost' : 'primary'}">${f ? 'Change file' : 'Select PDF'}</span>
            <input class="pw" type="password" name="password_${side}" value="${escapeHtml(dualPw[side])}" placeholder="Password, if protected" autocomplete="off" aria-label="${i === 0 ? 'First' : 'Second'} PDF password">
          </label>`;
      }).join('')}</div>
      <div class="dual-foot"><button class="btn primary huge" id="runBtn" type="button" ${available ? '' : 'disabled'}>${escapeHtml(tool.action || 'Compare')}</button></div>`;
  }

  function renderStart() {
    busy = false;
    if (tool.input === 'text') root.innerHTML = textHtml();
    else if (tool.input === 'dual') { root.innerHTML = dualHtml(); wireDual(); }
    else if (!files.length) { root.innerHTML = dropHtml(); wirePicker(); return; }
    else { root.innerHTML = filesHtml(); wireFiles(); }
    $('#runBtn').addEventListener('click', run);
  }

  function rerender() { remember(); renderStart(); }

  function addFiles(list) {
    const incoming = [...list];
    if (!incoming.length) return;
    const tooBig = incoming.find(f => f.size > maxMb * 1024 * 1024);
    if (tooBig) { toast(`${tooBig.name} is larger than ${sizeText(maxMb)}.${premium ? '' : ' Premium raises the limit.'}`, true); return; }
    files = tool.multiple ? files.concat(incoming) : [incoming[0]];
    if (files.length > plan.max_files) {
      files = files.slice(0, plan.max_files);
      toast(`Your plan handles ${plan.max_files} files at once, so the rest were left out.`, true);
    }
    rerender();
  }

  function wireDropTarget(el, onFiles) {
    el.addEventListener('dragover', e => { e.preventDefault(); el.classList.add('drag'); });
    el.addEventListener('dragleave', e => { if (!el.contains(e.relatedTarget)) el.classList.remove('drag'); });
    el.addEventListener('drop', e => { e.preventDefault(); el.classList.remove('drag'); if (e.dataTransfer.files.length) onFiles(e.dataTransfer.files); });
  }

  function wirePicker() {
    const input = $('#fileInput');
    input.addEventListener('change', () => addFiles(input.files));
    wireDropTarget($('#drop'), addFiles);
  }

  function wireFiles() {
    wireDropTarget($('#drop'), addFiles);
    const more = $('#moreInput');
    if (more) more.addEventListener('change', () => addFiles(more.files));
    $$('[data-remove]', root).forEach(b => b.addEventListener('click', () => { files.splice(+b.dataset.remove, 1); rerender(); }));
    $$('[data-up]', root).forEach(b => b.addEventListener('click', () => { const i = +b.dataset.up; [files[i - 1], files[i]] = [files[i], files[i - 1]]; rerender(); }));
    $$('[data-down]', root).forEach(b => b.addEventListener('click', () => { const i = +b.dataset.down; [files[i + 1], files[i]] = [files[i], files[i + 1]]; rerender(); }));
    $('#clearBtn').addEventListener('click', () => { files = []; rerender(); });
  }

  function wireDual() {
    $$('[data-side]', root).forEach(zone => {
      const side = zone.dataset.side;
      const input = $(`[data-side-input="${side}"]`, zone);
      const set = list => {
        const f = list[0];
        if (!f) return;
        if (f.size > maxMb * 1024 * 1024) { toast(`${f.name} is larger than ${sizeText(maxMb)}.`, true); return; }
        $$('.pw', root).forEach(el => { dualPw[el.name.replace('password_', '')] = el.value; });
        dual[side] = f;
        renderStart();
      };
      input.addEventListener('change', () => set(input.files));
      wireDropTarget(zone, set);
      $('.pw', zone).addEventListener('click', e => e.preventDefault());
    });
  }

  // ------------------------------------------------------------------ run
  function buildRequest() {
    const fd = new FormData();
    let endpoint = tool.endpoint;
    if (tool.input === 'files') {
      if (files.length < (tool.minFiles || 1)) throw new Error(tool.minFiles > 1 ? `Add at least ${tool.minFiles} files.` : 'Select a file first.');
      if (tool.filesField) files.forEach(f => fd.append(tool.filesField, f));
      else if (files.length > 1 && tool.batchEndpoint) { endpoint = tool.batchEndpoint; files.forEach(f => fd.append('files', f)); }
      else fd.append('file', files[0]);
    } else if (tool.input === 'dual') {
      if (!dual.left || !dual.right) throw new Error('Select both PDF files first.');
      fd.append('left', dual.left);
      fd.append('right', dual.right);
      fd.append('password_left', $('[name="password_left"]', root).value);
      fd.append('password_right', $('[name="password_right"]', root).value);
    }
    collect(fd);
    if (tool.slug === 'html-to-pdf' && !String(fd.get('html') || '').trim() && !String(fd.get('url') || '').trim()) throw new Error('Paste some HTML first.');
    return { endpoint, fd };
  }

  function upload(endpoint, fd, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', endpoint, true);
      xhr.setRequestHeader('X-Sashova-Tool', tool.slug);
      xhr.upload.onprogress = e => { if (e.lengthComputable) onProgress(Math.round(e.loaded / e.total * 100)); };
      xhr.onerror = () => reject(new Error('The upload stopped. Check your internet connection and try again.'));
      xhr.onload = () => {
        let data = {};
        try { data = JSON.parse(xhr.responseText || '{}'); } catch { /* not JSON */ }
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else if (xhr.status === 413 && !data.detail) reject(new Error('This upload is too big to send at once. Try fewer or smaller files.'));
        else reject(new Error(data.detail || `The server couldn't accept this (error ${xhr.status}).`));
      };
      xhr.send(fd);
    });
  }

  function progressHtml() {
    return `<div class="status" aria-live="polite">
        <div class="ring" id="ring"><span id="pct">0%</span></div>
        <h2 id="stage">Uploading</h2>
        <div class="meta"><span id="elapsed"></span><span id="eta"></span></div>
        <p class="hint">Keep this tab open until your file is ready.</p>
      </div>`;
  }

  function setProgress(stage, pct, elapsed, eta) {
    $('#ring').style.setProperty('--p', pct);
    $('#pct').textContent = `${pct}%`;
    $('#stage').textContent = stage;
    $('#elapsed').textContent = elapsed != null ? `${fmtTime(elapsed)} so far` : '';
    $('#eta').textContent = eta ? `about ${fmtTime(eta)} left` : '';
  }

  async function poll(jid) {
    for (;;) {
      const d = await (await api(`/api/jobs/${jid}`)).json();
      if (d.state === 'done') return d;
      if (d.state === 'error') throw new Error(d.error || 'Processing failed.');
      setProgress(d.stage || 'Working', d.progress || 0, d.elapsed, d.eta);
      await new Promise(r => setTimeout(r, 600));
    }
  }

  function resultHtml(d) {
    const stats = [];
    if (d.original_size_text && d.output_size_text && d.saved_percent != null) {
      stats.push(`<div class="stat"><small>Before</small><b>${d.original_size_text}</b></div>`,
        `<div class="stat"><small>After</small><b>${d.output_size_text}</b></div>`,
        `<div class="stat good"><small>Saved</small><b>${d.saved_percent}%</b></div>`);
    } else if (d.output_size_text) {
      stats.push(`<div class="stat"><small>File size</small><b>${d.output_size_text}</b></div>`);
    }
    const batch = (d.results && d.results.length) ? `<ul class="batch">${d.results.slice(0, 20).map(r => `<li><span>${escapeHtml(r.name || r.file || 'File')}</span><span>${r.saved_percent != null ? escapeHtml(r.saved_percent + '% smaller') : escapeHtml(r.engine || r.state || 'Done')}</span></li>`).join('')}</ul>` : '';
    const zip = String(d.download_name || '').toLowerCase().endsWith('.zip');
    const next = (tool.next || []).map(n => `<a class="mini-card" href="/${escapeHtml(n.slug)}">${n.icon}<span>${escapeHtml(n.name)}</span></a>`).join('');
    return `<div class="status">
        <div class="done-icon">${I(ICON.check, 38)}</div>
        <h2>Your file is ready</h2>
        <p class="muted">${escapeHtml(d.message || 'Done.')}</p>
        <div class="stats">${stats.join('')}</div>
        ${batch}
        <div class="done-actions">
          <a class="btn primary huge" href="/api/jobs/${d.id}/download">${I(ICON.download)} ${zip ? 'Download all (ZIP)' : 'Download'}</a>
          <button class="link-btn" id="againBtn" type="button">Start over with new files</button>
        </div>
        <p class="hint">We delete this file from our servers after ${BOOT.retention_minutes} minutes.</p>
        ${next ? `<div class="continue"><p>Continue with</p><div>${next}</div></div>` : ''}
      </div>`;
  }

  function errorHtml(msg) {
    return `<div class="status">
        <div class="err-icon">${I(ICON.alert, 38)}</div>
        <h2>That didn't work</h2>
        <p class="muted" style="max-width:52ch">${escapeHtml(msg)}</p>
        <div class="done-actions"><button class="btn primary big" id="retryBtn" type="button">Try again</button></div>
      </div>`;
  }

  function bringIntoView() {
    const top = root.getBoundingClientRect().top + window.scrollY - 92;
    if (window.scrollY > top) window.scrollTo({ top, behavior: 'auto' });
  }

  async function run() {
    if (busy) return;
    let req;
    try { req = buildRequest(); } catch (e) { toast(e.message, true); return; }
    if (plan.max_request_mb) {
      const total = (tool.input === 'dual' ? [dual.left, dual.right] : files).filter(Boolean).reduce((n, f) => n + f.size, 0);
      if (total > plan.max_request_mb * 1024 * 1024 * 0.97) {
        toast(`These files add up to ${fmtBytes(total)}. One task can upload ${plan.max_request_mb} MB in total, so try fewer files.`, true);
        return;
      }
    }
    remember();
    busy = true;
    root.innerHTML = progressHtml();
    bringIntoView();
    try {
      const data = await upload(req.endpoint, req.fd, p => setProgress('Uploading', p, null, null));
      if (!data.job_id) throw new Error("The server didn't start the task. Please try again.");
      setProgress('Starting', 0, 0, null);
      const done = await poll(data.job_id);
      root.innerHTML = resultHtml(done);
      $('#againBtn').addEventListener('click', () => { files = []; dual = { left: null, right: null }; renderStart(); bringIntoView(); });
      const tpl = $('#ad-result-tpl');
      if (tpl && tpl.content.childElementCount && !$('.result-ad')) {
        const box = document.createElement('div');
        box.className = 'result-ad';
        box.appendChild(tpl.content.cloneNode(true));
        root.after(box);
        pushAd(box);
      }
      bringIntoView();
    } catch (e) {
      root.innerHTML = errorHtml(e.message);
      $('#retryBtn').addEventListener('click', renderStart);
    } finally {
      busy = false;
    }
  }

  window.addEventListener('beforeunload', e => { if (busy) { e.preventDefault(); e.returnValue = ''; } });
  renderStart();
})();
