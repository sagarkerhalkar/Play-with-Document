/* PDF editor (edit-pdf page). */
(() => {
const { $, $$, toast, api } = window.NT;
if (!document.getElementById('editorFile')) return;
function postFormWithUpload(endpoint, fd, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest(); xhr.open('POST', endpoint, true);
    xhr.upload.onprogress = e => { if (e.lengthComputable && onProgress) onProgress(Math.round(e.loaded / e.total * 100)); };
    xhr.onerror = () => reject(new Error('Upload failed. Check your internet connection and try again.'));
    xhr.onload = () => { let data = {}; try { data = JSON.parse(xhr.responseText || '{}'); } catch {} if (xhr.status >= 200 && xhr.status < 300) resolve(data); else reject(new Error(data.detail || `Request failed (${xhr.status})`)); };
    xhr.send(fd);
  });
}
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
    editorState.sid=d.sid;editorState.pages=d.pages;editorState.page=1;editorState.version=d.version;$('#editorFilename').textContent=d.filename;$('#editorMeta').textContent=`${d.pages} pages, ${d.size_text}`;$('#pageCount').textContent=d.pages;$('#editorDownload').href=`/api/editor/${d.sid}/download`;$('#editorEmpty').classList.add('hidden');$('#editorWorkspace').classList.remove('hidden');buildPageList();await loadPage(1);toast('PDF ready')
  }catch(e){toast(e.message,true);$('#editorFile').value=''}finally{status.classList.add('hidden')}
};
async function applyEditorResponse(resp,{rebuild=false}={}){const d=await resp.json();editorState.pages=d.pages;editorState.version=d.version;$('#editorMeta').textContent=`${d.pages} pages, ${d.size_text}`;$('#pageCount').textContent=d.pages;if(editorState.page>d.pages)editorState.page=Math.max(1,d.pages);if(rebuild)buildPageList();else refreshCurrentThumb();await loadPage(editorState.page)}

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
})();
