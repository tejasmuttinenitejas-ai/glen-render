// ===== Glen render-server client — paste into a <script> block in index.html =====
window.__glenBin = window.__glenBin || {};   // filename -> base64 (uploaded originals + rendered outputs)
window.__glenPrev = window.__glenPrev || {}; // filename -> [jpeg data URLs]
const GLEN_RENDER_EP = '/api/render_proxy.php';

const _b64 = u8 => { let s = ''; for (let i = 0; i < u8.length; i += 32768) s += String.fromCharCode.apply(null, u8.subarray(i, i + 32768)); return btoa(s); };
async function glenFileB64(file) { return _b64(new Uint8Array(await file.arrayBuffer())); }
async function glenGzBody(obj) { // gzip+base64 (your Hostinger WAF workaround)
  const s = new Blob([JSON.stringify(obj)]).stream().pipeThrough(new CompressionStream('gzip'));
  return { gz: _b64(new Uint8Array(await new Response(s).arrayBuffer())) };
}
async function glenRender(endpoint, body) {
  const r = await fetch(GLEN_RENDER_EP, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(await glenGzBody({ endpoint, ...body })) });
  if (!r.ok) throw new Error('render server ' + r.status);
  return r.json();
}
function glenSaveB64(name, b64) {
  const u8 = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([u8])); a.download = name;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}

const GLEN_RENDER_TOOL = { type: 'function', function: {
  name: 'glen_render',
  description: 'Create or edit PPTX/PDF/DOCX/XLSX by running a script on the render server (real Linux: PptxGenJS, python-pptx, pypdf, reportlab, LibreOffice). ' +
    'lang "node": const P=require("pptxgenjs") for new decks, any layout/shape/chart. lang "python": python-pptx/pypdf for editing uploaded files in place (original design kept). ' +
    'Uploaded files listed in "files" are in the working dir by name. The script MUST save ./out.pptx (or out.pdf/out.docx/out.xlsx). ' +
    'Result = validation warnings + slide previews. If warnings/overflow/errors, fix the script and call again. When it is clean, tell the user the file is ready.',
  parameters: { type: 'object', properties: {
    lang: { type: 'string', enum: ['node', 'python'] },
    script: { type: 'string', description: 'Full script source' },
    files: { type: 'array', items: { type: 'string' }, description: 'Names of session files to upload to the server' },
    name: { type: 'string', description: 'Final filename for the user, e.g. deck.pptx' } },
  required: ['lang', 'script'] } } };

async function glenRenderTool(args) { // returns { toolText, images[] }
  const files = (args.files || []).filter(n => window.__glenBin[n]).map(n => ({ name: n, b64: window.__glenBin[n] }));
  const r = await glenRender('/run', { lang: args.lang || 'node', script: args.script || '', files, dpi: 55 });
  if (r.ok && r.b64) {
    const ext = r.name.split('.').pop(), name = args.name || ('output.' + ext);
    window.__glenBin[name] = r.b64; window.__glenPrev[name] = r.previews || [];
    if (typeof registerArtifactVersion === 'function') try { registerArtifactVersion(name, '[binary ' + ext + ' on render server]', 'AI'); } catch (e) {}
    r.finalName = name;
  }
  const slim = { ok: r.ok, file: r.finalName, error: r.error, log: r.log, check: r.check, pages: r.pages };
  return { toolText: JSON.stringify(slim), images: r.previews || [] };
}
