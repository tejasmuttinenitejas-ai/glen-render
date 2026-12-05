import os, base64, tempfile, shutil, subprocess, resource, glob, uuid
from typing import List, Optional
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

KEY = os.environ.get("RENDER_KEY", "")
app = FastAPI()

def auth(k):
    if not KEY or k != KEY:
        raise HTTPException(401, "bad key")

def _lim():
    resource.setrlimit(resource.RLIMIT_CPU, (90, 90))
    resource.setrlimit(resource.RLIMIT_FSIZE, (150 * 2**20,) * 2)

def sh(cmd, cwd, t=90):
    env = {**os.environ, "NODE_PATH": os.environ.get("NODE_PATH", "") + ":/usr/lib/node_modules:/usr/local/lib/node_modules"}
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=t, preexec_fn=_lim, env=env)
        return p.returncode, (p.stdout + p.stderr)[-4000:]
    except subprocess.TimeoutExpired:
        return 124, "timeout"

def previews(path, d, dpi=60, maxp=40):
    """office file -> pdf -> jpeg data URLs. returns (pages, [dataurl])"""
    pdf = path
    if not path.endswith(".pdf"):
        prof = f"file:///tmp/lo_{uuid.uuid4().hex}"
        sh(["soffice", f"-env:UserInstallation={prof}", "--headless", "--convert-to", "pdf", "--outdir", d, path], d, 120)
        pdf = os.path.splitext(path)[0] + ".pdf"
        if not os.path.exists(pdf):
            return 0, []
    sh(["pdftoppm", "-r", str(dpi), "-jpeg", "-l", str(maxp), pdf, d + "/pv"], d, 90)
    imgs = sorted(glob.glob(d + "/pv*.jpg"))
    out = ["data:image/jpeg;base64," + base64.b64encode(open(i, "rb").read()).decode() for i in imgs]
    return len(imgs), out

def check_pptx(p):
    try:
        from pptx import Presentation
        pr = Presentation(p)
        w = []
        for i, s in enumerate(pr.slides, 1):
            for sh_ in s.shapes:
                if sh_.left is not None and sh_.width is not None and (
                    sh_.left < 0 or sh_.top < 0 or sh_.left + sh_.width > pr.slide_width or sh_.top + sh_.height > pr.slide_height):
                    w.append(f"slide {i}: '{sh_.name}' extends outside the slide")
        return {"valid": True, "slides": len(pr.slides), "warnings": w[:20]}
    except Exception as e:
        return {"valid": False, "error": str(e)}

def pack(d, name, preview, dpi, log="", rc=0):
    p = f"{d}/{name}"
    if not os.path.exists(p):
        return {"ok": False, "error": f"{name} was not created", "log": log}
    r = {"ok": rc == 0, "name": name, "b64": base64.b64encode(open(p, "rb").read()).decode(), "log": log}
    if name.endswith(".pptx"):
        r["check"] = check_pptx(p)
    if preview:
        r["pages"], r["previews"] = previews(p, d, dpi)
    return r

class Run(BaseModel):
    lang: str = "node"              # node | python
    script: str                     # must write ./out.pptx | out.pdf | out.docx | out.xlsx
    files: List[dict] = []          # [{name, b64}] -> available in cwd
    preview: bool = True
    dpi: int = 60

@app.post("/run")
def run(r: Run, x_api_key: Optional[str] = Header(None)):
    auth(x_api_key)
    d = tempfile.mkdtemp(prefix="rs_")
    try:
        for f in r.files:
            open(f"{d}/{os.path.basename(f['name'])}", "wb").write(base64.b64decode(f["b64"]))
        if r.lang == "python":
            open(f"{d}/s.py", "w").write(r.script); cmd = ["python3", "s.py"]
        else:
            open(f"{d}/s.js", "w").write(r.script); cmd = ["node", "s.js"]
        rc, log = sh(cmd, d)
        out = next((n for n in ("out.pptx", "out.pdf", "out.docx", "out.xlsx") if os.path.exists(f"{d}/{n}")), None)
        if not out:
            return {"ok": False, "error": "script did not create out.pptx/out.pdf/out.docx/out.xlsx", "log": log}
        return pack(d, out, r.preview, r.dpi, log, rc)
    finally:
        shutil.rmtree(d, ignore_errors=True)

class Conv(BaseModel):
    name: str
    b64: str
    dpi: int = 60

@app.post("/preview")   # preview/validate an existing pptx/docx/xlsx/pdf (e.g. user upload)
def preview(r: Conv, x_api_key: Optional[str] = Header(None)):
    auth(x_api_key)
    d = tempfile.mkdtemp(prefix="rs_")
    try:
        n = os.path.basename(r.name)
        open(f"{d}/{n}", "wb").write(base64.b64decode(r.b64))
        res = {"ok": True, "name": n}
        if n.endswith(".pptx"):
            res["check"] = check_pptx(f"{d}/{n}")
        res["pages"], res["previews"] = previews(f"{d}/{n}", d, r.dpi)
        return res
    finally:
        shutil.rmtree(d, ignore_errors=True)

class Html(BaseModel):
    html: str
    format: str = "A4"
    landscape: bool = False
    preview: bool = True

@app.post("/pdf/html")  # HTML (KaTeX/CDN ok) -> real PDF via Chromium
def pdf_html(r: Html, x_api_key: Optional[str] = Header(None)):
    auth(x_api_key)
    from playwright.sync_api import sync_playwright
    d = tempfile.mkdtemp(prefix="rs_")
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(args=["--no-sandbox"])
            pg = b.new_page()
            pg.set_content(r.html, wait_until="networkidle", timeout=30000)
            pg.pdf(path=f"{d}/out.pdf", format=r.format, landscape=r.landscape, print_background=True,
                   margin={"top": "15mm", "bottom": "15mm", "left": "15mm", "right": "15mm"})
            b.close()
        return pack(d, "out.pdf", r.preview, 60)
    finally:
        shutil.rmtree(d, ignore_errors=True)

@app.get("/health")
def health():
    return {"ok": True}
