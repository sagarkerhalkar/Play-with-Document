const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

function toast(message, error=false){
  const t=$('#toast'); t.textContent=message; t.className='toast show'+(error?' error':'');
  clearTimeout(window.__toastTimer); window.__toastTimer=setTimeout(()=>t.className='toast',3300);
}
async function api(url,opt={}){
  const r=await fetch(url,opt);
  if(!r.ok){let d={};try{d=await r.json()}catch{};throw new Error(d.detail||`Request failed (${r.status})`)}
  return r;
}
function fmtBytes(n){if(n==null)return'—';let v=Number(n);for(const u of ['B','KB','MB','GB','TB']){if(v<1024||u==='TB')return`${v.toFixed(2)} ${u}`;v/=1024}}
function fmtTime(sec){if(sec==null||!isFinite(sec))return'—';sec=Math.max(0,Math.round(sec));if(sec<60)return`${sec}s`;const m=Math.floor(sec/60),s=sec%60;if(m<60)return`${m}m ${s}s`;const h=Math.floor(m/60);return`${h}h ${m%60}m`}

function downloadLabel(d){
  if(d.download_name&&String(d.download_name).toLowerCase().endsWith('.zip'))return 'Download all results (ZIP)';
  return 'Download result';
}
function resetFileInput(inputSelector,nameSelector=null){
  const input=$(inputSelector); if(input)input.value='';
  if(nameSelector){const name=$(nameSelector);if(name)name.textContent=name.dataset.defaultText||'Choose a file';}
}
function fullEmpty(kind){
  const copy=kind==='video'?'Ready to encode':'Ready to compress';
  const sub=kind==='video'?'Choose the next video and start compression.':'Choose the next PDF file(s) and start compression.';
  return `<div class="job-empty"><span>0%</span><b>${copy}</b><p>${sub}</p></div>`;
}
function armNextTask(container,resetFn){
  if(!container||!resetFn)return;
  const dl=container.querySelector('.job-download');
  const again=container.querySelector('.job-new');
  const reset=()=>{resetFn();toast('Ready for the next task');};
  if(dl)dl.addEventListener('click',()=>setTimeout(reset,700),{once:true});
  if(again)again.addEventListener('click',reset,{once:true});
}

// --------------------------- Navigation ---------------------------
function openView(id,focus=null){
  $$('.view').forEach(v=>v.classList.toggle('active',v.id===id));
  $$('.nav-tab').forEach(b=>b.classList.toggle('active',b.dataset.open===id));
  window.scrollTo({top:0,behavior:'instant'});
  if(focus){setTimeout(()=>{const card=document.querySelector(`[data-toolbox="${focus}"]`);if(card){card.classList.add('focus');card.scrollIntoView({behavior:'smooth',block:'center'});setTimeout(()=>card.classList.remove('focus'),1600)}},100)}
}
$$('[data-open]').forEach(el=>el.addEventListener('click',()=>openView(el.dataset.open,el.dataset.focus||null)));

// --------------------------- Job UI ---------------------------
function fullJobHTML(label){return `<div class="job-box"><div class="job-head"><div><small>${label.toUpperCase()}</small><strong class="jobStage">Starting…</strong></div><div class="job-percent">0%</div></div><div class="progress-track"><div class="progress-fill" style="width:0%"></div></div><div class="job-meta"><span class="jobElapsed">Elapsed 0s</span><span class="jobEta">ETA —</span></div><div class="jobResult"></div></div>`}
function miniJobHTML(){return `<div class="mini-progress"><div class="mini-progress-head"><b class="miniStage">Starting…</b><b class="miniPct">0%</b></div><div class="mini-bar"><i style="width:0%"></i></div><small><span class="miniElapsed">Elapsed 0s</span><span class="miniEta">ETA —</span></small><div class="miniResult"></div></div>`}
function updateDock(d){
  const dock=$('#taskDock');
  if(d.state==='done'||d.state==='error'){setTimeout(()=>dock.classList.add('hidden'),2200);return}
  dock.classList.remove('hidden');
  dock.innerHTML=`<div class="dock-row"><b>${d.stage||'Working'}</b><b>${d.progress||0}%</b></div><div class="dock-track"><i style="width:${d.progress||0}%"></i></div><small>Elapsed ${fmtTime(d.elapsed)} · ETA ${fmtTime(d.eta)}</small>`;
}
function updateFull(container,d){
  container.querySelector('.job-percent').textContent=`${d.progress||0}%`;
  container.querySelector('.progress-fill').style.width=`${d.progress||0}%`;
  container.querySelector('.jobStage').textContent=d.stage||'Working';
  container.querySelector('.jobElapsed').textContent=`Elapsed ${fmtTime(d.elapsed)}`;
  container.querySelector('.jobEta').textContent=`ETA ${fmtTime(d.eta)}`;
  updateDock(d);
  if(d.state==='error'){container.querySelector('.jobResult').innerHTML=`<div class="result-note">${escapeHtml(d.error||'Processing failed')}</div>`}
  if(d.state==='done'){
    const metrics=[];
    if(d.original_size_text)metrics.push(`<div class="result-item"><span>Original</span><b>${d.original_size_text}</b></div>`);
    if(d.output_size_text)metrics.push(`<div class="result-item"><span>Output</span><b>${d.output_size_text}</b></div>`);
    if(d.saved_percent!=null)metrics.push(`<div class="result-item"><span>Saved</span><b>${d.saved_percent}%</b></div>`);
    const extra=d.encoder?`<div class="result-note">Encoder: ${escapeHtml(d.encoder)}</div>`:'';
    const batch=(d.results&&d.results.length)?`<div class="batch-results"><div class="batch-title">Results</div>${d.results.map((r,i)=>`<div class="batch-row"><span>${i+1}. ${escapeHtml(r.name||r.file||'File')}</span><b>${r.original_size!=null?`${fmtBytes(r.original_size)} → ${fmtBytes(r.output_size)}`:escapeHtml(r.engine||r.state||'done')}</b><em>${r.saved_percent!=null?`${r.saved_percent}% saved`:escapeHtml(r.state||'')}</em></div>`).join('')}</div>`:'';
    container.querySelector('.jobResult').innerHTML=`${metrics.length?`<div class="result-grid">${metrics.join('')}</div>`:''}${batch}${extra}<div class="result-note ${d.meaningful?'good':''}">${escapeHtml(d.message||'Complete')}</div><a class="solid-btn full job-download" href="/api/jobs/${d.id}/download">${downloadLabel(d)}</a><button class="ghost-btn full job-new" type="button">Process another file</button>`;
  }
}
function updateMini(container,d){
  container.querySelector('.miniStage').textContent=d.stage||'Working';
  container.querySelector('.miniPct').textContent=`${d.progress||0}%`;
  container.querySelector('.mini-bar i').style.width=`${d.progress||0}%`;
  container.querySelector('.miniElapsed').textContent=`Elapsed ${fmtTime(d.elapsed)}`;
  container.querySelector('.miniEta').textContent=`ETA ${fmtTime(d.eta)}`;
  updateDock(d);
  if(d.state==='error')container.querySelector('.miniResult').innerHTML=`<div class="mini-result">${escapeHtml(d.error||'Failed')}</div>`;
  if(d.state==='done'){const rows=(d.results&&d.results.length)?`<div class="mini-batch">${d.results.slice(0,8).map(r=>`<div><span>${escapeHtml(r.file||r.name||'File')}</span><b>${escapeHtml(r.engine||r.state||'done')}</b></div>`).join('')}${d.results.length>8?`<small>+${d.results.length-8} more</small>`:''}</div>`:'';container.querySelector('.miniResult').innerHTML=`<div class="mini-result">${escapeHtml(d.message||'Complete')}${rows}<br>${d.output_size_text?`Output: <b>${d.output_size_text}</b><br>`:''}<a class="job-download" href="/api/jobs/${d.id}/download">${downloadLabel(d)}</a><button class="link-btn job-new" type="button">Process another file</button></div>`}
}
async function pollJob(jid,container,full=true){
  while(true){
    const d=await (await api(`/api/jobs/${jid}`)).json();
    full?updateFull(container,d):updateMini(container,d);
    if(d.state==='done')return d;
    if(d.state==='error')throw new Error(d.error||'Processing failed');
    await new Promise(r=>setTimeout(r,520));
  }
}
function postFormWithUpload(endpoint,fd,onProgress){
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest();xhr.open('POST',endpoint,true);
    xhr.upload.onprogress=e=>{if(e.lengthComputable&&onProgress)onProgress(Math.round(e.loaded/e.total*100))};
    xhr.onerror=()=>reject(new Error('Upload failed. Check the network/server and try again.'));
    xhr.onload=()=>{let data={};try{data=JSON.parse(xhr.responseText||'{}')}catch{};if(xhr.status>=200&&xhr.status<300)resolve(data);else reject(new Error(data.detail||`Request failed (${xhr.status})`))};
    xhr.send(fd);
  });
}
function renderUploadProgress(container,pct,full,label){
  if(full){
    container.querySelector('.jobStage').textContent='Uploading file';container.querySelector('.job-percent').textContent=`${pct}%`;container.querySelector('.progress-fill').style.width=`${pct}%`;container.querySelector('.jobElapsed').textContent='Upload phase';container.querySelector('.jobEta').textContent='Processing starts next';
  }else{
    container.querySelector('.miniStage').textContent='Uploading file';container.querySelector('.miniPct').textContent=`${pct}%`;container.querySelector('.mini-bar i').style.width=`${pct}%`;container.querySelector('.miniElapsed').textContent='Upload phase';container.querySelector('.miniEta').textContent='Processing starts next';
  }
  const dock=$('#taskDock');dock.classList.remove('hidden');dock.innerHTML=`<div class="dock-row"><b>Uploading ${escapeHtml(label)}</b><b>${pct}%</b></div><div class="dock-track"><i style="width:${pct}%"></i></div><small>Processing begins after upload</small>`;
}
async function startJob(endpoint,fd,container,{full=false,label='Processing',reset=null}={}){
  container.innerHTML=full?fullJobHTML(label):miniJobHTML();
  try{
    const data=await postFormWithUpload(endpoint,fd,p=>renderUploadProgress(container,p,full,label));
    if(!data.job_id)throw new Error('Server did not create a processing job.');
    const result=await pollJob(data.job_id,container,full);
    armNextTask(container,reset);
    return result;
  }catch(e){toast(e.message,true);throw e}
}
function escapeHtml(v){return String(v??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]))}

// --------------------------- PDF Editor ---------------------------
const editorState={sid:null,pages:0,page:1,version:1,tool:'select',selected:null,point:null,zoom:'fit',thumbObserver:null};
function showPageLoading(show){$('#pageLoading').classList.toggle('hidden',!show)}
function thumbUrl(page){return `/api/editor/${editorState.sid}/thumb/${page}?v=${editorState.version}`}
function pageUrl(page){return `/api/editor/${editorState.sid}/page/${page}?dpi=128&v=${editorState.version}`}
function spansUrl(page){return `/api/editor/${editorState.sid}/spans/${page}?v=${editorState.version}`}
function initThumbObserver(){
  editorState.thumbObserver?.disconnect();
  editorState.thumbObserver=new IntersectionObserver(entries=>{for(const e of entries){if(!e.isIntersecting)continue;const img=e.target.querySelector('img[data-src]');if(img&&!img.src){img.src=img.dataset.src;img.onload=()=>e.target.querySelector('.thumb-skeleton')?.remove()}editorState.thumbObserver.unobserve(e.target)}},{root:$('#pageList'),rootMargin:'240px 0px'});
}
function buildPageList(){
  const list=$('#pageList'); list.innerHTML=''; initThumbObserver();
  const frag=document.createDocumentFragment();
  for(let i=1;i<=editorState.pages;i++){
    const el=document.createElement('div');el.className='page-thumb'+(i===editorState.page?' active':'');el.dataset.page=i;
    el.innerHTML=`<div class="thumb-frame"><div class="thumb-skeleton"></div><img data-src="${thumbUrl(i)}" alt="Page ${i}"></div><small>Page ${i}</small>`;
    el.onclick=()=>loadPage(i);frag.appendChild(el);
  }
  list.appendChild(frag); $$('.page-thumb').forEach(el=>editorState.thumbObserver.observe(el));
}
function refreshCurrentThumb(){
  const el=document.querySelector(`.page-thumb[data-page="${editorState.page}"]`); if(!el)return;
  const img=el.querySelector('img'); img.src=`${thumbUrl(editorState.page)}&r=${Date.now()}`; img.dataset.src=img.src; el.querySelector('.thumb-skeleton')?.remove();
}
async function loadPage(page){
  if(!editorState.sid)return; editorState.page=page;editorState.selected=null;editorState.point=null;clearSelectionUI();
  $$('.page-thumb').forEach(x=>x.classList.toggle('active',+x.dataset.page===page));
  $('#placementMarker').classList.add('hidden');showPageLoading(true);
  try{
    const img=$('#pageImage');
    const imgPromise=new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=reject;img.src=`${pageUrl(page)}&r=${Date.now()}`});
    const spansPromise=api(spansUrl(page)).then(r=>r.json());
    const [,data]=await Promise.all([imgPromise,spansPromise]);renderSpans(data.spans||[]);
  }catch(e){toast(e.message,true)}finally{showPageLoading(false)}
}
function renderSpans(spans){
  const layer=$('#textLayer');layer.innerHTML='';
  for(const s of spans){const d=document.createElement('div');d.className='text-hit';d.style.left=`${s.x*100}%`;d.style.top=`${s.y*100}%`;d.style.width=`${s.w*100}%`;d.style.height=`${s.h*100}%`;d.title=s.text;d.onclick=ev=>{ev.stopPropagation();if(['select','highlight','redact'].includes(editorState.tool))selectSpan(s,d)};layer.appendChild(d)}
}
function selectSpan(s,el){
  editorState.selected=s;editorState.point=null;$$('.text-hit').forEach(x=>x.classList.remove('selected'));el.classList.add('selected');
  $('#inspectorContext').textContent=`Page ${editorState.page} · text selected`;
  if(editorState.tool==='select'){$('#selectPanel .inspector-empty').classList.add('hidden');$('#textEditFields').classList.remove('hidden');$('#selectedText').value=s.text;$('#selectedSize').value=Number(s.font_size||11).toFixed(1);$('#selectedColor').value=s.color||'#000000';$('#selectedFont').textContent=`Detected font: ${s.font||'PDF font'}`}
  if(editorState.tool==='highlight')$('#highlightSelected').textContent=s.text;
  if(editorState.tool==='redact')$('#redactSelected').textContent=s.text;
}
function clearSelectionUI(){
  editorState.selected=null;$$('.text-hit').forEach(x=>x.classList.remove('selected'));$('#inspectorContext').textContent='Nothing selected';
  $('#selectPanel .inspector-empty')?.classList.remove('hidden');$('#textEditFields')?.classList.add('hidden');
  $('#highlightSelected').textContent='Nothing selected';$('#redactSelected').textContent='Nothing selected';
}
function setEditorTool(tool){
  editorState.tool=tool;editorState.point=null;editorState.selected=null;$('#placementMarker').classList.add('hidden');
  $$('.command').forEach(x=>x.classList.toggle('active',x.dataset.tool===tool));
  ['select','text','image','signature','highlight','redact'].forEach(n=>$(`#${n}Panel`)?.classList.toggle('hidden',n!==tool));
  const hints={select:'Click text to select and edit',text:'Click the page where new text should begin',image:'Choose an image, then click its placement point',signature:'Draw/upload a signature, then click its placement point',highlight:'Click text to highlight',redact:'Click text to permanently redact'};$('#canvasHint').textContent=hints[tool];clearSelectionUI();
}
$$('.command').forEach(b=>b.onclick=()=>setEditorTool(b.dataset.tool));
$$('.zoom').forEach(b=>b.onclick=()=>{editorState.zoom=b.dataset.zoom;$$('.zoom').forEach(x=>x.classList.toggle('active',x===b));const c=$('#pdfCanvas');c.classList.toggle('fit',editorState.zoom==='fit');if(editorState.zoom==='fit')c.removeAttribute('data-zoom');else c.dataset.zoom=editorState.zoom});

$('#editorFile').onchange=async()=>{
  const f=$('#editorFile').files[0];if(!f)return;const fd=new FormData();fd.append('file',f);fd.append('password',$('#editorPassword')?.value||'');const status=$('#editorOpenStatus');status.classList.remove('hidden');
  try{
    const d=await postFormWithUpload('/api/editor/open',fd,p=>{status.querySelector('span').textContent='Uploading PDF';status.querySelector('b').textContent=`${p}%`;status.querySelector('em').style.width=`${p}%`});
    status.querySelector('span').textContent='Preparing editor';status.querySelector('b').textContent='…';status.querySelector('em').style.width='100%';
    editorState.sid=d.sid;editorState.pages=d.pages;editorState.page=1;editorState.version=d.version;$('#editorFilename').textContent=d.filename;$('#editorMeta').textContent=`${d.pages} pages · ${d.size_text}`;$('#pageCount').textContent=d.pages;$('#editorDownload').href=`/api/editor/${d.sid}/download`;$('#editorEmpty').classList.add('hidden');$('#editorWorkspace').classList.remove('hidden');buildPageList();await loadPage(1);toast('PDF ready')
  }catch(e){toast(e.message,true);$('#editorFile').value=''}finally{status.classList.add('hidden')}
};
async function applyEditorResponse(resp,{rebuild=false}={}){const d=await resp.json();editorState.pages=d.pages;editorState.version=d.version;$('#editorMeta').textContent=`${d.pages} pages · ${d.size_text}`;$('#pageCount').textContent=d.pages;if(editorState.page>d.pages)editorState.page=Math.max(1,d.pages);if(rebuild)buildPageList();else refreshCurrentThumb();await loadPage(editorState.page)}

$('#pdfCanvas').onclick=e=>{
  if(!['text','image','signature'].includes(editorState.tool)||!editorState.sid)return;
  const r=$('#pdfCanvas').getBoundingClientRect();editorState.point={x:(e.clientX-r.left)/r.width,y:(e.clientY-r.top)/r.height};const m=$('#placementMarker');m.style.left=`${editorState.point.x*100}%`;m.style.top=`${editorState.point.y*100}%`;m.classList.remove('hidden');$('#inspectorContext').textContent=`Page ${editorState.page} · placement selected`;
};
$('#applyTextEdit').onclick=async()=>{if(!editorState.selected)return toast('Select text first',true);const s=editorState.selected;try{const r=await api(`/api/editor/${editorState.sid}/replace`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page:editorState.page,bbox:s.bbox,text:$('#selectedText').value,font_size:+$('#selectedSize').value,color:$('#selectedColor').value,font:s.font,origin:s.origin})});await applyEditorResponse(r);toast('Text updated')}catch(e){toast(e.message,true)}};
$('#placeTextBtn').onclick=async()=>{if(!editorState.point)return toast('Click the placement point on the page first',true);const text=$('#newText').value;if(!text.trim())return toast('Enter text first',true);try{const r=await api(`/api/editor/${editorState.sid}/add-text`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page:editorState.page,x:editorState.point.x,y:editorState.point.y,text,font_size:+$('#newTextSize').value,color:$('#newTextColor').value,width_pct:+$('#newTextWidth').value,height_pct:+$('#newTextHeight').value})});await applyEditorResponse(r);toast('Text placed')}catch(e){toast(e.message,true)}};
async function placeImageBlob(blob,name,width){if(!editorState.point)return toast('Click the placement point on the PDF first',true);const fd=new FormData();fd.append('file',blob,name);fd.append('page',editorState.page);fd.append('x',editorState.point.x);fd.append('y',editorState.point.y);fd.append('width_pct',width);const r=await api(`/api/editor/${editorState.sid}/add-image`,{method:'POST',body:fd});await applyEditorResponse(r)}
$('#imageWidth').oninput=e=>$('#imageWidthVal').textContent=`${e.target.value}%`;$('#signatureWidth').oninput=e=>$('#signatureWidthVal').textContent=`${e.target.value}%`;
$('#placeImageBtn').onclick=async()=>{const f=$('#imageFile').files[0];if(!f)return toast('Choose an image first',true);try{await placeImageBlob(f,f.name,+$('#imageWidth').value);toast('Image placed')}catch(e){toast(e.message,true)}};
const sigCanvas=$('#signatureCanvas'),ctx=sigCanvas.getContext('2d');ctx.lineWidth=4;ctx.lineCap='round';ctx.strokeStyle='#111827';let drawing=false,last=null;function sigPos(e){const r=sigCanvas.getBoundingClientRect();return[(e.clientX-r.left)*sigCanvas.width/r.width,(e.clientY-r.top)*sigCanvas.height/r.height]};sigCanvas.onpointerdown=e=>{drawing=true;last=sigPos(e);sigCanvas.setPointerCapture(e.pointerId)};sigCanvas.onpointermove=e=>{if(!drawing)return;const p=sigPos(e);ctx.beginPath();ctx.moveTo(...last);ctx.lineTo(...p);ctx.stroke();last=p};sigCanvas.onpointerup=()=>drawing=false;$('#clearSignature').onclick=()=>ctx.clearRect(0,0,sigCanvas.width,sigCanvas.height);let sigMode='draw';$$('.sig-tab').forEach(b=>b.onclick=()=>{sigMode=b.dataset.sig;$$('.sig-tab').forEach(x=>x.classList.toggle('active',x===b));$('#sigDraw').classList.toggle('hidden',sigMode!=='draw');$('#sigUpload').classList.toggle('hidden',sigMode!=='upload')});
$('#placeSignatureBtn').onclick=async()=>{try{if(sigMode==='upload'){const f=$('#signatureFile').files[0];if(!f)return toast('Choose a signature image first',true);await placeImageBlob(f,f.name,+$('#signatureWidth').value)}else{const blob=await new Promise(r=>sigCanvas.toBlob(r,'image/png'));if(!blob)return toast('Draw a signature first',true);await placeImageBlob(blob,'signature.png',+$('#signatureWidth').value)}toast('Signature placed')}catch(e){toast(e.message,true)}};
$('#highlightBtn').onclick=async()=>{if(!editorState.selected)return toast('Select text first',true);try{const r=await api(`/api/editor/${editorState.sid}/highlight`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page:editorState.page,bbox:editorState.selected.bbox})});await applyEditorResponse(r);toast('Text highlighted')}catch(e){toast(e.message,true)}};
$('#redactBtn').onclick=async()=>{if(!editorState.selected)return toast('Select text first',true);if(!confirm('Permanently redact this selected text?'))return;try{const r=await api(`/api/editor/${editorState.sid}/redact`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page:editorState.page,bbox:editorState.selected.bbox})});await applyEditorResponse(r);toast('Text redacted')}catch(e){toast(e.message,true)}};
async function rotate(deg){try{const r=await api(`/api/editor/${editorState.sid}/rotate`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page:editorState.page,degrees:deg})});await applyEditorResponse(r);toast('Page rotated')}catch(e){toast(e.message,true)}}$('#rotateLeft').onclick=()=>rotate(270);$('#rotateRight').onclick=()=>rotate(90);
$('#applyOrder').onclick=async()=>{try{const r=await api(`/api/editor/${editorState.sid}/reorder`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({spec:$('#pageOrder').value||`1-${editorState.pages}`})});editorState.page=1;await applyEditorResponse(r,{rebuild:true});toast('Page order updated')}catch(e){toast(e.message,true)}};
$('#duplicatePage').onclick=async()=>{if(!editorState.sid)return;const pages=[];for(let i=1;i<=editorState.pages;i++){pages.push(i);if(i===editorState.page)pages.push(i)}try{const r=await api(`/api/editor/${editorState.sid}/reorder`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({spec:pages.join(',')})});await applyEditorResponse(r,{rebuild:true});toast('Page duplicated')}catch(e){toast(e.message,true)}};
$('#deletePage').onclick=async()=>{if(editorState.pages<=1)return toast('A PDF must keep at least one page',true);if(!confirm(`Delete page ${editorState.page}?`))return;const pages=[];for(let i=1;i<=editorState.pages;i++)if(i!==editorState.page)pages.push(i);try{const r=await api(`/api/editor/${editorState.sid}/reorder`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({spec:pages.join(',')})});if(editorState.page>pages.length)editorState.page=pages.length;await applyEditorResponse(r,{rebuild:true});toast('Page deleted')}catch(e){toast(e.message,true)}};
$('#undoBtn').onclick=async()=>{try{const r=await api(`/api/editor/${editorState.sid}/undo`,{method:'POST'});await applyEditorResponse(r,{rebuild:true});toast('Undone')}catch(e){toast(e.message,true)}};$('#resetBtn').onclick=async()=>{if(!confirm('Reset all edits and return to the original PDF?'))return;try{const r=await api(`/api/editor/${editorState.sid}/reset`,{method:'POST'});editorState.page=1;await applyEditorResponse(r,{rebuild:true});toast('Reset to original')}catch(e){toast(e.message,true)}};

// --------------------------- Drop zones ---------------------------
function wireDrop(boxSelector,inputSelector,nameSelector){const box=$(boxSelector),input=$(inputSelector),name=$(nameSelector);if(!box||!input)return;if(name&&!name.dataset.defaultText)name.dataset.defaultText=name.textContent;box.addEventListener('dragover',e=>{e.preventDefault();box.classList.add('drag')});box.addEventListener('dragleave',()=>box.classList.remove('drag'));box.addEventListener('drop',e=>{e.preventDefault();box.classList.remove('drag');if(e.dataTransfer.files.length){input.files=e.dataTransfer.files;input.dispatchEvent(new Event('change'))}});input.onchange=()=>{const files=[...input.files];if(!files.length||!name)return;const total=files.reduce((n,f)=>n+f.size,0);name.textContent=files.length===1?`${files[0].name} · ${fmtBytes(total)}`:`${files.length} files selected · ${fmtBytes(total)}`}}
wireDrop('#pdf-compress .drop-box','#pdfCompressFile','#pdfCompressName');wireDrop('#video .drop-box','#videoCompressFile','#videoCompressName');

// --------------------------- Compression ---------------------------
$('#startPdfCompress').onclick=async()=>{const files=[...$('#pdfCompressFile').files];if(!files.length)return toast('Choose one or more PDFs first',true);const fd=new FormData();const mode=$('input[name="pdfmode"]:checked').value;fd.append('mode',mode);fd.append('password',$('#pdfCompressPassword')?.value||'');let endpoint='/api/compress/pdf';let label='PDF compression';if(files.length===1){fd.append('file',files[0])}else{files.forEach(f=>fd.append('files',f));endpoint='/api/compress/pdf-batch';label=`Compressing ${files.length} PDFs`}$('#startPdfCompress').disabled=true;try{await startJob(endpoint,fd,$('#pdfProgress'),{full:true,label,reset:()=>{resetFileInput('#pdfCompressFile','#pdfCompressName');$('#pdfProgress').innerHTML=fullEmpty('pdf');$('#startPdfCompress').disabled=false}})}finally{$('#startPdfCompress').disabled=false}};
$('#startVideoCompress').onclick=async()=>{const f=$('#videoCompressFile').files[0];if(!f)return toast('Choose a video first',true);const fd=new FormData();fd.append('file',f);fd.append('mode',$('input[name="videomode"]:checked').value);fd.append('resolution',$('#videoResolution').value);$('#startVideoCompress').disabled=true;try{await startJob('/api/compress/video',fd,$('#videoProgress'),{full:true,label:'Video compression',reset:()=>{resetFileInput('#videoCompressFile','#videoCompressName');$('#videoProgress').innerHTML=fullEmpty('video');$('#startVideoCompress').disabled=false}})}finally{$('#startVideoCompress').disabled=false}};

// --------------------------- Utility jobs ---------------------------
async function runFileJob({button,fileInput,endpoint,progress,extra=null,multiple=false,afterReset=null}){const btn=$(button),input=$(fileInput),box=$(progress);const files=[...input.files];if(!files.length)return toast('Choose a file first',true);const fd=new FormData();if(multiple)files.forEach(f=>fd.append('files',f));else fd.append('file',files[0]);try{if(extra)extra(fd)}catch(e){toast(e.message||'Check the options and try again',true);return}btn.disabled=true;try{await startJob(endpoint,fd,box,{full:false,reset:()=>{input.value='';box.innerHTML='';btn.disabled=false;if(afterReset)afterReset()}})}finally{btn.disabled=false}}
$('#officeBtn').onclick=async()=>{const files=[...$('#officeFile').files];if(!files.length)return toast('Choose one or more Office files first',true);const fd=new FormData();fd.append('engine',$('#officeEngine').value);let endpoint='/api/tools/office-pdf';if(files.length===1)fd.append('file',files[0]);else{files.forEach(f=>fd.append('files',f));endpoint='/api/tools/office-pdf-batch'}$('#officeBtn').disabled=true;try{await startJob(endpoint,fd,$('#officeProgress'),{full:false,label:'Office to PDF',reset:()=>{$('#officeFile').value='';$('#officeProgress').innerHTML=''}})}finally{$('#officeBtn').disabled=false}};
$('#pdfWordBtn').onclick=async()=>{const files=[...$('#pdfWordFile').files];if(!files.length)return toast('Choose one or more PDFs first',true);const fd=new FormData();fd.append('mode',$('#pdfWordMode').value);fd.append('password',$('#pdfWordPassword')?.value||'');let endpoint='/api/tools/pdf-word';if(files.length===1)fd.append('file',files[0]);else{files.forEach(f=>fd.append('files',f));endpoint='/api/tools/pdf-word-batch'}$('#pdfWordBtn').disabled=true;try{await startJob(endpoint,fd,$('#pdfWordProgress'),{full:false,label:'PDF to Word',reset:()=>{$('#pdfWordFile').value='';$('#pdfWordProgress').innerHTML=''}})}finally{$('#pdfWordBtn').disabled=false}};
$('#textPdfBtn').onclick=async()=>{const text=$('#textPdfText').value;if(!text.trim())return toast('Enter text first',true);const fd=new FormData();fd.append('text',text);$('#textPdfBtn').disabled=true;try{await startJob('/api/tools/text-pdf',fd,$('#textPdfProgress'),{full:false,reset:()=>{$('#textPdfText').value='';$('#textPdfProgress').innerHTML=''}})}finally{$('#textPdfBtn').disabled=false}};
$('#splitBtn').onclick=()=>runFileJob({button:'#splitBtn',fileInput:'#splitFile',endpoint:'/api/tools/split',progress:'#splitProgress',extra:fd=>{fd.append('spec',$('#splitSpec').value||'1');fd.append('password',$('#splitPassword')?.value||'')}});
$('#mergeBtn').onclick=()=>runFileJob({button:'#mergeBtn',fileInput:'#mergeFiles',endpoint:'/api/tools/merge',progress:'#mergeProgress',multiple:true,extra:fd=>fd.append('password',$('#mergePassword')?.value||'')});
$('#imagesBtn').onclick=()=>runFileJob({button:'#imagesBtn',fileInput:'#imagesFile',endpoint:'/api/tools/pdf-images',progress:'#imagesProgress',extra:fd=>{fd.append('dpi',$('#imagesDpi').value);fd.append('image_format',$('#imagesFormat').value);fd.append('quality',$('#imagesQuality').value);fd.append('output_mode',$('#imagesMode').value);fd.append('password',$('#imagesPassword')?.value||'')}});
$('#imagesPdfBtn').onclick=()=>runFileJob({button:'#imagesPdfBtn',fileInput:'#imagesPdfFiles',endpoint:'/api/tools/images-pdf',progress:'#imagesPdfProgress',multiple:true,extra:fd=>{fd.append('merge',$('#imagesPdfMerge').value);fd.append('page_size',$('#imagesPdfPageSize').value);fd.append('orientation',$('#imagesPdfOrientation').value);fd.append('margin',$('#imagesPdfMargin').value);fd.append('order',$('#imagesPdfOrder').value)}});
$('#imageConvertBtn').onclick=()=>runFileJob({button:'#imageConvertBtn',fileInput:'#imageConvertFile',endpoint:'/api/tools/image-convert',progress:'#imageConvertProgress',extra:fd=>{fd.append('target',$('#imageTarget').value);fd.append('quality',$('#imageQuality').value)}});

$('#removePagesBtn').onclick=()=>runFileJob({button:'#removePagesBtn',fileInput:'#removePagesFile',endpoint:'/api/tools/remove-pages',progress:'#removePagesProgress',extra:fd=>{const spec=$('#removePagesSpec').value.trim();if(!spec)throw new Error('Enter pages to remove, for example 2,5-7');fd.append('spec',spec);fd.append('password',$('#removePagesPassword')?.value||'')},afterReset:()=>{$('#removePagesSpec').value=''}});
$('#rotatePdfBtn').onclick=()=>runFileJob({button:'#rotatePdfBtn',fileInput:'#rotatePdfFile',endpoint:'/api/tools/rotate-pdf',progress:'#rotatePdfProgress',extra:fd=>{fd.append('degrees',$('#rotatePdfDegrees').value);fd.append('spec',$('#rotatePdfSpec').value.trim());fd.append('password',$('#rotatePdfPassword')?.value||'')},afterReset:()=>{$('#rotatePdfSpec').value=''}});
$('#pageNumbersBtn').onclick=()=>runFileJob({button:'#pageNumbersBtn',fileInput:'#pageNumbersFile',endpoint:'/api/tools/page-numbers',progress:'#pageNumbersProgress',extra:fd=>{fd.append('position',$('#pageNumbersPosition').value);fd.append('start_number',$('#pageNumbersStart').value);fd.append('font_size',$('#pageNumbersSize').value);fd.append('password',$('#pageNumbersPassword')?.value||'')}});
$('#watermarkBtn').onclick=()=>{if(!$('#watermarkText').value.trim())return toast('Enter watermark text first',true);return runFileJob({button:'#watermarkBtn',fileInput:'#watermarkFile',endpoint:'/api/tools/watermark',progress:'#watermarkProgress',extra:fd=>{fd.append('text',$('#watermarkText').value);fd.append('opacity',$('#watermarkOpacity').value);fd.append('font_size',$('#watermarkSize').value);fd.append('password',$('#watermarkPassword')?.value||'')},afterReset:()=>{$('#watermarkText').value=''}})};
$('#protectBtn').onclick=()=>{if(!$('#protectPassword').value)return toast('Enter a new PDF password first',true);return runFileJob({button:'#protectBtn',fileInput:'#protectFile',endpoint:'/api/tools/protect-pdf',progress:'#protectProgress',extra:fd=>{fd.append('password',$('#protectPassword').value);fd.append('current_password',$('#protectCurrentPassword')?.value||'')},afterReset:()=>{$('#protectPassword').value=''}})};
$('#unlockBtn').onclick=()=>runFileJob({button:'#unlockBtn',fileInput:'#unlockFile',endpoint:'/api/tools/unlock-pdf',progress:'#unlockProgress',extra:fd=>fd.append('password',$('#unlockPassword').value),afterReset:()=>{$('#unlockPassword').value=''}});
$('#repairBtn').onclick=()=>runFileJob({button:'#repairBtn',fileInput:'#repairFile',endpoint:'/api/tools/repair-pdf',progress:'#repairProgress',extra:fd=>fd.append('password',$('#repairPassword')?.value||'')});


$('#pdfPptBtn').onclick=()=>runFileJob({button:'#pdfPptBtn',fileInput:'#pdfPptFile',endpoint:'/api/tools/pdf-powerpoint',progress:'#pdfPptProgress',extra:fd=>{fd.append('password',$('#pdfPptPassword').value||'');fd.append('dpi',$('#pdfPptDpi').value)}});
$('#pdfExcelBtn').onclick=()=>runFileJob({button:'#pdfExcelBtn',fileInput:'#pdfExcelFile',endpoint:'/api/tools/pdf-excel',progress:'#pdfExcelProgress',extra:fd=>fd.append('password',$('#pdfExcelPassword').value||'')});
$('#htmlPdfBtn').onclick=async()=>{const html=$('#htmlPdfText').value,url=$('#htmlPdfUrl').value;if(!html.trim()&&!url.trim())return toast('Paste HTML or enter a web URL first',true);const fd=new FormData();fd.append('html',html);fd.append('url',url);$('#htmlPdfBtn').disabled=true;try{await startJob('/api/tools/html-pdf',fd,$('#htmlPdfProgress'),{full:false,label:'HTML to PDF',reset:()=>{$('#htmlPdfProgress').innerHTML='';$('#htmlPdfText').value='';$('#htmlPdfUrl').value=''}})}finally{$('#htmlPdfBtn').disabled=false}};
$('#pdfaBtn').onclick=()=>runFileJob({button:'#pdfaBtn',fileInput:'#pdfaFile',endpoint:'/api/tools/pdfa',progress:'#pdfaProgress',extra:fd=>{fd.append('level',$('#pdfaLevel').value);fd.append('password',$('#pdfaPassword').value||'')}});
$('#ocrBtn').onclick=()=>runFileJob({button:'#ocrBtn',fileInput:'#ocrFile',endpoint:'/api/tools/ocr-pdf',progress:'#ocrProgress',extra:fd=>{fd.append('language',$('#ocrLanguage').value||'eng');fd.append('dpi',$('#ocrDpi').value);fd.append('password',$('#ocrPassword').value||'')}});
$('#cropBtn').onclick=()=>runFileJob({button:'#cropBtn',fileInput:'#cropFile',endpoint:'/api/tools/crop-pdf',progress:'#cropProgress',extra:fd=>{fd.append('left',$('#cropLeft').value);fd.append('top',$('#cropTop').value);fd.append('right',$('#cropRight').value);fd.append('bottom',$('#cropBottom').value);fd.append('spec',$('#cropSpec').value||'');fd.append('password',$('#cropPassword').value||'')}});
$('#signBtn').onclick=()=>{if(!$('#signText').value.trim())return toast('Enter signature text first',true);return runFileJob({button:'#signBtn',fileInput:'#signFile',endpoint:'/api/tools/sign-text',progress:'#signProgress',extra:fd=>{fd.append('signature',$('#signText').value);fd.append('page',$('#signPage').value);fd.append('x',$('#signX').value);fd.append('y',$('#signY').value);fd.append('size',$('#signSize').value);fd.append('password',$('#signPassword').value||'')}})};
$('#redactTextBtn').onclick=()=>{if(!$('#redactText').value.trim())return toast('Enter text to redact first',true);return runFileJob({button:'#redactTextBtn',fileInput:'#redactFile',endpoint:'/api/tools/redact-text',progress:'#redactTextProgress',extra:fd=>{fd.append('text',$('#redactText').value);fd.append('password',$('#redactPassword').value||'')}})};
$('#compareBtn').onclick=async()=>{const lf=$('#compareLeft').files[0],rf=$('#compareRight').files[0];if(!lf||!rf)return toast('Choose both PDF files first',true);const fd=new FormData();fd.append('left',lf);fd.append('right',rf);fd.append('password_left',$('#compareLeftPassword').value||'');fd.append('password_right',$('#compareRightPassword').value||'');$('#compareBtn').disabled=true;try{await startJob('/api/tools/compare-pdf',fd,$('#compareProgress'),{full:false,label:'PDF comparison',reset:()=>{$('#compareLeft').value='';$('#compareRight').value='';$('#compareLeftPassword').value='';$('#compareRightPassword').value='';$('#compareProgress').innerHTML=''}})}finally{$('#compareBtn').disabled=false}};
$('#formsBtn').onclick=()=>runFileJob({button:'#formsBtn',fileInput:'#formsFile',endpoint:'/api/tools/pdf-forms',progress:'#formsProgress',extra:fd=>{fd.append('values',$('#formsValues').value||'{}');fd.append('password',$('#formsPassword').value||'')}});
$('#markdownBtn').onclick=()=>runFileJob({button:'#markdownBtn',fileInput:'#markdownFile',endpoint:'/api/tools/pdf-markdown',progress:'#markdownProgress',extra:fd=>fd.append('password',$('#markdownPassword').value||'')});
$('#fileUnlockBtn').onclick=()=>{if(!$('#fileUnlockPassword').value)return toast('Enter the current file password first',true);return runFileJob({button:'#fileUnlockBtn',fileInput:'#fileUnlockFile',endpoint:'/api/tools/remove-file-password',progress:'#fileUnlockProgress',extra:fd=>fd.append('password',$('#fileUnlockPassword').value),afterReset:()=>{$('#fileUnlockPassword').value=''}})};

$('#imagesMode').onchange=()=>{const extract=$('#imagesMode').value==='extract';$('#imagesFormat').disabled=extract;$('#imagesDpi').disabled=extract;$('#imagesQuality').disabled=extract};

// Initial health/capability check never blocks page render.
setTimeout(async()=>{try{const d=await (await api('/api/health')).json();if(!d.ok)throw new Error('Engine unavailable');const st=$('.top-status');if(st)st.innerHTML=`<span class="status-dot"></span><span>Local engine v${escapeHtml(d.version)}</span><b>:3462</b>`}catch{toast('Local engine health check failed',true)}},250);
