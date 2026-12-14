/* Generic tool screen: choose files -> options -> upload -> progress -> download. */
(() => {
  const { $, $$, BOOT, toast, api, fmtBytes, fmtTime, escapeHtml, pushAd } = window.NT;
  const tool = BOOT.tool;
  const root = $('#tool-app');
  if (!tool || !root) return;

  const plan = BOOT.plan || {};
  const available = !BOOT.capabilities || BOOT.capabilities.available !== false;
  const isVideo = tool.kind === 'video';
  const maxMb = isVideo ? plan.max_video_mb : plan.max_file_mb;
  const premium = !!(BOOT.user && BOOT.user.premium);
  const fields = (tool.fields || []).filter(f => !(f.privateOnly && !(BOOT.features || {}).html_url));
  const textFields = fields.filter(f => f.type === 'textarea');
  const optionFields = tool.input === 'text' ? fields.filter(f => f.type !== 'textarea') : fields;

  let files = [];            // for "files" input
  let dual = { left: null, right: null };
  const dualPw = { left: '', right: '' };
  let busy = false;

  const kindWord = { pdf: 'PDF', office: 'document', image: 'image', video: 'video', any: 'file' }[tool.kind] || 'file';
  const plural = tool.multiple ? `${kindWord} files` : `${kindWord} file`;
  const limitNote = () => `Up to ${maxMb} MB per file${tool.multiple ? `, ${plan.max_files} files at a time` : ''}${premium ? '' : ' on the Free plan'}.`;

  // ------------------------------------------------------------------ fields
  function fieldHtml(f) {
    const id = `f_${f.name}`;
    const req = f.required ? ' required' : '';
    const val = f.default ?? '';
    if (f.type === 'hidden') return `<input type="hidden" name="${f.name}" value="${escapeHtml(val)}">`;
    if (f.type === 'cards') {
      const opts = f.options.map(o => `<label class="choice"><input type="radio" name="${f.name}" value="${escapeHtml(o.value)}"${String(o.value) === String(val) ? ' checked' : ''}><b>${escapeHtml(o.label)}</b><span>${escapeHtml(o.hint || '')}</span></label>`).join('');
      return `<div class="cards-field"><div class="cards-label" id="lbl_${f.name}">${escapeHtml(f.label)}</div><div class="cards" role="radiogroup" aria-labelledby="lbl_${f.name}">${opts}</div></div>`;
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
    const wide = f.type === 'textarea' ? ' wide' : '';
    return `<label class="field${wide}" for="${id}">${escapeHtml(f.label)}${control}${f.help ? `<small>${escapeHtml(f.help)}</small>` : ''}</label>`;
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
      const v = el.value;
      if (f.required && !String(v).trim()) throw new Error(`Enter ${f.label.toLowerCase()} first.`);
      fd.append(f.name, v);
    }
  }

  // ------------------------------------------------------------------ screens
  function pickerSheet() {
    const accept = escapeHtml(tool.accept || '');
    return `<label class="sheet dropzone" id="drop">
        <input id="fileInput" type="file" accept="${accept}" ${tool.multiple ? 'multiple' : ''} hidden ${available ? '' : 'disabled'}>
        <h2>Select ${plural}</h2>
        <p>or drop ${tool.multiple ? 'them' : 'it'} on this page</p>
        <span class="btn primary big">Select ${plural}</span>
        <span class="sheet-note">${limitNote()} Files are deleted after ${BOOT.retention_minutes} minutes.</span>
      </label>`;
  }

  function filesSheet() {
    const rows = files.map((f, i) => `<li>
        <span class="ord">${i + 1}</span>
        <span class="fname" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>
        <span class="fsize">${fmtBytes(f.size)}</span>
        ${tool.reorder && files.length > 1 ? `<button class="icon-btn" type="button" data-up="${i}" aria-label="Move ${escapeHtml(f.name)} up" ${i === 0 ? 'disabled' : ''}>▲</button><button class="icon-btn" type="button" data-down="${i}" aria-label="Move ${escapeHtml(f.name)} down" ${i === files.length - 1 ? 'disabled' : ''}>▼</button>` : ''}
        <button class="icon-btn" type="button" data-remove="${i}" aria-label="Remove ${escapeHtml(f.name)}">✕</button>
      </li>`).join('');
    const more = tool.multiple ? `<label class="link-btn add-more">Add more files<input id="moreInput" type="file" accept="${escapeHtml(tool.accept || '')}" multiple hidden></label>` : '';
    const total = files.reduce((n, f) => n + f.size, 0);
    return `<div class="sheet files-sheet" id="drop">
        <ul class="file-lines">${rows}</ul>
        ${more}
        <div class="sheet-note">${files.length} file${files.length === 1 ? '' : 's'}, ${fmtBytes(total)} in total${tool.reorder && files.length > 1 ? '. The order above is the order in the result.' : '.'}</div>
      </div>`;
  }

  function optionsBlock() {
    const opts = optionFields.filter(f => f.type !== 'hidden');
    const hidden = optionFields.filter(f => f.type === 'hidden').map(fieldHtml).join('');
    const body = opts.length ? `<h3>Options</h3><div class="fields">${opts.map(fieldHtml).join('')}</div>` : '';
    const btnClass = tool.danger ? 'btn danger big' : 'btn primary big';
    return `<div class="options">${body}${hidden}
        <div class="action-row"><button class="${btnClass}" id="runBtn" type="button" ${available ? '' : 'disabled'}>${escapeHtml(tool.action || 'Start')}</button>
        ${tool.input === 'files' ? '<button class="link-btn" id="clearBtn" type="button">Choose different files</button>' : ''}</div>
      </div>`;
  }

  function renderStart() {
    busy = false;
    if (tool.input === 'text') {
      root.innerHTML = `<div class="sheet">${textFields.map(f => `<label class="field" for="f_${f.name}">${escapeHtml(f.label)}<textarea class="write" id="f_${f.name}" name="${f.name}" placeholder="${escapeHtml(f.placeholder || '')}">${escapeHtml(f.default ?? '')}</textarea></label>`).join('')}</div>${optionsBlock()}`;
    } else if (tool.input === 'dual') {
      root.innerHTML = `<div class="dual">${['left', 'right'].map((side, i) => `
          <label class="sheet dropzone" data-side="${side}">
            <input type="file" accept=".pdf,application/pdf" hidden data-side-input="${side}">
            <h2>${i === 0 ? 'First' : 'Second'} PDF</h2>
            <p class="dual-name">${dual[side] ? escapeHtml(dual[side].name) + ', ' + fmtBytes(dual[side].size) : 'Select or drop a PDF'}</p>
            <span class="btn ${dual[side] ? 'ghost' : 'primary'}">${dual[side] ? 'Change file' : 'Select PDF'}</span>
            <input class="pw" type="password" name="password_${side}" value="${escapeHtml(dualPw[side])}" placeholder="Password (if protected)" autocomplete="off" aria-label="${i === 0 ? 'First' : 'Second'} PDF password">
          </label>`).join('')}</div>${optionsBlock()}`;
      wireDual();
    } else if (!files.length) {
      root.innerHTML = pickerSheet();
      wirePicker();
      return;
    } else {
      root.innerHTML = filesSheet() + optionsBlock();
      wireFiles();
    }
    $('#runBtn').addEventListener('click', run);
  }

  function addFiles(list) {
    const incoming = [...list];
    if (!incoming.length) return;
    const tooBig = incoming.find(f => f.size > maxMb * 1024 * 1024);
    if (tooBig) {
      toast(`${tooBig.name} is larger than ${maxMb} MB.${premium ? '' : ' Premium raises the limit.'}`, true);
      return;
    }
    files = tool.multiple ? files.concat(incoming) : [incoming[0]];
    if (files.length > plan.max_files) {
      files = files.slice(0, plan.max_files);
      toast(`Only ${plan.max_files} files can be processed at once on your plan.`, true);
    }
    renderStart();
  }

  function wireDropTarget(el, onFiles) {
    el.addEventListener('dragover', e => { e.preventDefault(); el.classList.add('drag'); });
    el.addEventListener('dragleave', () => el.classList.remove('drag'));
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
    $$('[data-remove]', root).forEach(b => b.addEventListener('click', () => { files.splice(+b.dataset.remove, 1); renderStart(); }));
    $$('[data-up]', root).forEach(b => b.addEventListener('click', () => { const i = +b.dataset.up; [files[i - 1], files[i]] = [files[i], files[i - 1]]; renderStart(); }));
    $$('[data-down]', root).forEach(b => b.addEventListener('click', () => { const i = +b.dataset.down; [files[i + 1], files[i]] = [files[i], files[i + 1]]; renderStart(); }));
    const clear = $('#clearBtn');
    if (clear) clear.addEventListener('click', () => { files = []; renderStart(); });
  }

  function wireDual() {
    $$('[data-side]', root).forEach(zone => {
      const side = zone.dataset.side;
      const input = $(`[data-side-input="${side}"]`, zone);
      const set = list => {
        const f = list[0];
        if (!f) return;
        if (f.size > maxMb * 1024 * 1024) return toast(`${f.name} is larger than ${maxMb} MB.`, true);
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
      if (files.length < (tool.minFiles || 1)) throw new Error(tool.minFiles > 1 ? `Select at least ${tool.minFiles} files.` : 'Select a file first.');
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
    if (tool.input === 'text' && tool.slug === 'html-to-pdf' && !String(fd.get('html') || '').trim() && !String(fd.get('url') || '').trim()) {
      throw new Error('Paste some HTML first.');
    }
    return { endpoint, fd };
  }

  function upload(endpoint, fd, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', endpoint, true);
      xhr.upload.onprogress = e => { if (e.lengthComputable) onProgress(Math.round(e.loaded / e.total * 100)); };
      xhr.onerror = () => reject(new Error('Upload failed. Check your internet connection and try again.'));
      xhr.onload = () => {
        let data = {};
        try { data = JSON.parse(xhr.responseText || '{}'); } catch { /* ignore */ }
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else if (xhr.status === 413 && !data.detail) reject(new Error('This upload is too big to send at once. Try fewer or smaller files.'));
        else reject(new Error(data.detail || `The server could not accept this (${xhr.status}).`));
      };
      xhr.send(fd);
    });
  }

  function progressSheet() {
    root.innerHTML = `<div class="sheet progress-sheet" aria-live="polite">
        <p class="stage" id="stage">Uploading</p>
        <div class="pct" id="pct">0%</div>
        <div class="bar"><i id="bar"></i></div>
        <div class="meta"><span id="elapsed"></span><span id="eta"></span></div>
        <p class="sheet-note">You can keep this tab open while it works. Don't close it until you download the result.</p>
      </div>`;
  }

  function bringIntoView() {
    const top = root.getBoundingClientRect().top + window.scrollY - 84;
    if (window.scrollY > top) window.scrollTo({ top, behavior: 'auto' });
  }

  function setProgress(stage, pct, elapsed, eta) {
    $('#stage').textContent = stage;
    $('#pct').textContent = `${pct}%`;
    $('#bar').style.width = `${pct}%`;
    $('#elapsed').textContent = elapsed != null ? `Time so far ${fmtTime(elapsed)}` : '';
    $('#eta').textContent = eta ? `About ${fmtTime(eta)} left` : '';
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

  function resultSheet(d) {
    const stats = [];
    if (d.original_size_text && d.output_size_text && d.saved_percent != null) {
      stats.push(`<span>Before <b>${d.original_size_text}</b></span><span>After <b>${d.output_size_text}</b></span><span>Saved <b>${d.saved_percent}%</b></span>`);
    } else if (d.output_size_text) {
      stats.push(`<span>File size <b>${d.output_size_text}</b></span>`);
    }
    const batch = (d.results && d.results.length) ? `<ul class="batch">${d.results.slice(0, 20).map(r => `<li><span>${escapeHtml(r.name || r.file || 'File')}</span><span>${r.saved_percent != null ? escapeHtml(r.saved_percent + '% smaller') : escapeHtml(r.engine || r.state || 'done')}</span></li>`).join('')}</ul>` : '';
    const isZip = String(d.download_name || '').toLowerCase().endsWith('.zip');
    root.innerHTML = `<div class="sheet result">
        <div class="done-mark" aria-hidden="true">✓</div>
        <h2>Your file is ready</h2>
        <p class="sheet-note">${escapeHtml(d.message || 'Done.')}</p>
        <div class="result-stats">${stats.join('')}</div>
        ${batch}
        <div class="action-row"><a class="btn primary big" href="/api/jobs/${d.id}/download" id="dlBtn">${isZip ? 'Download all (ZIP)' : 'Download'}</a>
        <button class="link-btn" id="againBtn" type="button">Start again</button></div>
        <p class="sheet-note">The file will be deleted from our server after ${BOOT.retention_minutes} minutes.</p>
      </div><div class="result-ad" id="resultAd"></div>`;
    $('#againBtn').addEventListener('click', () => { files = []; dual = { left: null, right: null }; renderStart(); });
    const tpl = $('#ad-result-tpl');
    if (tpl && tpl.content.childElementCount) {
      const box = $('#resultAd');
      box.appendChild(tpl.content.cloneNode(true));
      pushAd(box);
    }
  }

  function errorSheet(msg) {
    root.innerHTML = `<div class="sheet error-sheet">
        <h2>That didn't work</h2>
        <p>${escapeHtml(msg)}</p>
        <div class="action-row"><button class="btn primary" id="retryBtn" type="button">Try again</button></div>
      </div>`;
    $('#retryBtn').addEventListener('click', renderStart);
  }

  async function run() {
    if (busy) return;
    let req;
    try { req = buildRequest(); } catch (e) { toast(e.message, true); return; }
    if (plan.max_request_mb) {
      const total = (tool.input === 'dual' ? [dual.left, dual.right] : files).filter(Boolean).reduce((n, f) => n + f.size, 0);
      if (total > plan.max_request_mb * 1024 * 1024 * 0.97) {
        toast(`Together these files are ${fmtBytes(total)}. One task can upload up to ${plan.max_request_mb} MB in total, so try fewer files.`, true);
        return;
      }
    }
    busy = true;
    progressSheet();
    bringIntoView();
    try {
      const data = await upload(req.endpoint, req.fd, p => setProgress('Uploading', p, null, null));
      if (!data.job_id) throw new Error('The server did not start the task. Please try again.');
      setProgress('Starting', 0, 0, null);
      const done = await poll(data.job_id);
      resultSheet(done);
      bringIntoView();
    } catch (e) {
      errorSheet(e.message);
    } finally {
      busy = false;
    }
  }

  window.addEventListener('beforeunload', e => { if (busy) { e.preventDefault(); e.returnValue = ''; } });
  renderStart();
})();
