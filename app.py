"""
Image -> WEBP Converter Platform (PNG, JPG, BMP, GIF, TIFF, etc.)
Run:  pip install flask pillow
      python app.py
Open: http://127.0.0.1:5000
"""
import io
import os
import zipfile
from flask import Flask, request, send_file, jsonify, render_template_string
from PIL import Image, ImageOps

MAX_IMAGES = 300
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".bmp", ".gif", ".tif", ".tiff",
              ".webp", ".ico", ".ppm", ".pgm", ".pbm", ".tga", ".dds", ".pcx", ".avif")
MAX_ZIP_MB = int(os.getenv("MAX_ZIP_MB", "200"))
MAX_UNCOMPRESSED_MB = int(os.getenv("MAX_UNCOMPRESSED_MB", "500"))
Image.MAX_IMAGE_PIXELS = 100_000_000

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_ZIP_MB * 1024 * 1024


def safe_path(name):
    """Block zip-slip paths and return a clean relative path (or None)."""
    name = name.replace("\\", "/")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    if parts[0] == "__MACOSX" or parts[-1].startswith("._"):
        return None
    return "/".join(parts)


def resize_image(img, mode, w, h, keep_aspect):
    """
    mode:
      original - no resize
      fit      - resize inside W x H box (keeps aspect if keep_aspect, else stretches)
      crop     - fill W x H exactly by centre-cropping (aspect ratio of W:H enforced)
    If only one of w/h is given, the other is computed from original aspect ratio.
    """
    if mode == "original" or (not w and not h):
        return img
    ow, oh = img.size

    if mode == "crop" and w and h:
        return ImageOps.fit(img, (w, h), Image.LANCZOS, centering=(0.5, 0.5))

    # one side missing -> derive from aspect ratio
    if w and not h:
        h = round(oh * w / ow)
    elif h and not w:
        w = round(ow * h / oh)

    if keep_aspect:
        scale = min(w / ow, h / oh)
        new = (max(1, round(ow * scale)), max(1, round(oh * scale)))
    else:
        new = (w, h)
    return img.resize(new, Image.LANCZOS)


@app.post("/convert")
def convert():
    f = request.files.get("zipfile")
    if not f or not f.filename.lower().endswith(".zip"):
        return jsonify(error="Please upload a .zip file."), 400

    mode = request.form.get("mode", "original")
    keep_aspect = request.form.get("keep_aspect") == "on"
    lossless = request.form.get("lossless") == "on"
    try:
        w = int(request.form.get("width") or 0)
        h = int(request.form.get("height") or 0)
        quality = max(1, min(100, int(request.form.get("quality") or 80)))
    except ValueError:
        return jsonify(error="Width, height and quality must be numbers."), 400
    if w < 0 or h < 0 or w > 20000 or h > 20000:
        return jsonify(error="Width/height must be between 1 and 20000."), 400
    if mode == "crop" and not (w and h):
        return jsonify(error="Crop mode needs both width and height."), 400

    try:
        zin = zipfile.ZipFile(io.BytesIO(f.read()))
    except zipfile.BadZipFile:
        return jsonify(error="Invalid or corrupted zip file."), 400

    entries = []
    total = 0
    for info in zin.infolist():
        if info.is_dir():
            continue
        path = safe_path(info.filename)
        if path and path.lower().endswith(IMAGE_EXTS):
            entries.append((info, path))
            total += info.file_size
    if not entries:
        return jsonify(error="No supported images found in the zip."), 400
    if len(entries) > MAX_IMAGES:
        return jsonify(error=f"Found {len(entries)} images. Maximum allowed is {MAX_IMAGES}."), 400
    if total > MAX_UNCOMPRESSED_MB * 1024 * 1024:
        return jsonify(error=f"Extracted size exceeds {MAX_UNCOMPRESSED_MB} MB."), 400

    out = io.BytesIO()
    failed = []
    used = set()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as zout:  # webp is already compressed
        for info, path in entries:
            try:
                with Image.open(io.BytesIO(zin.read(info))) as img:
                    img.load()
                    img = ImageOps.exif_transpose(img)  # fix phone-photo rotation
                    if img.mode not in ("RGB", "RGBA"):
                        img = img.convert("RGBA" if "A" in img.getbands() or "transparency" in img.info else "RGB")
                    img = resize_image(img, mode, w, h, keep_aspect)
                    buf = io.BytesIO()
                    img.save(buf, "WEBP", quality=quality, lossless=lossless, method=6)
                base = os.path.splitext(path)[0]
                name, n = base + ".webp", 1
                while name.lower() in used:  # a.png + a.jpg -> a.webp, a_1.webp
                    name, n = f"{base}_{n}.webp", n + 1
                used.add(name.lower())
                zout.writestr(name, buf.getvalue())
            except Exception as e:
                failed.append(f"{path}: {e}")
        if failed:
            zout.writestr("_errors.txt", "\n".join(failed))
    out.seek(0)
    resp = send_file(out, mimetype="application/zip", as_attachment=True,
                     download_name="converted_webp.zip")
    resp.headers["X-Converted"] = str(len(entries) - len(failed))
    resp.headers["X-Failed"] = str(len(failed))
    return resp


@app.errorhandler(413)
def too_large(_):
    return jsonify(error=f"Upload too large. Max {MAX_ZIP_MB} MB."), 413


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<title>Image to WEBP Converter</title>
<style>
 body{font-family:system-ui,sans-serif;background:#f4f6fa;margin:0;color:#1c2333}
 .card{max-width:560px;margin:40px auto;background:#fff;padding:28px;border-radius:14px;box-shadow:0 4px 20px #0001}
 h1{margin:0 0 4px;font-size:22px} p.sub{margin:0 0 20px;color:#667}
 label{display:block;font-weight:600;margin:14px 0 6px;font-size:14px}
 input[type=number],select{width:100%;padding:9px;border:1px solid #ccd;border-radius:8px;font-size:14px;box-sizing:border-box}
 .row{display:flex;gap:12px}.row>div{flex:1}
 .drop{border:2px dashed #99a;border-radius:10px;padding:22px;text-align:center;cursor:pointer;color:#556}
 .drop.on{background:#eef3ff;border-color:#3b6cf6}
 .chk{display:flex;align-items:center;gap:8px;margin-top:12px;font-weight:500}
 button{margin-top:20px;width:100%;padding:12px;background:#3b6cf6;color:#fff;border:0;border-radius:8px;font-size:15px;cursor:pointer}
 button:disabled{background:#9ab}
 #msg{margin-top:14px;font-size:14px}.err{color:#c0392b}.ok{color:#1e8449}
 small{color:#778}
</style></head><body>
<div class="card">
 <h1>Image → WEBP Converter</h1>
 <p class="sub">Upload a .zip (folders allowed, max {{max}} images: PNG, JPG, BMP, GIF, TIFF, etc.). Get a .zip back with the same folder structure.</p>
 <form id="f">
  <div class="drop" id="drop">Click or drop your .zip here<br><small id="fname">No file selected</small>
   <input type="file" name="zipfile" id="file" accept=".zip" hidden></div>

  <label>Resize mode</label>
  <select name="mode" id="mode">
   <option value="original">Keep original size</option>
   <option value="fit">Fit within width × height</option>
   <option value="crop">Crop to exact width × height (fixed aspect ratio)</option>
  </select>

  <div class="row" id="size">
   <div><label>Width (px)</label><input type="number" name="width" min="1" max="20000" placeholder="auto"></div>
   <div><label>Height (px)</label><input type="number" name="height" min="1" max="20000" placeholder="auto"></div>
  </div>
  <small>Leave one blank to calculate it from the original aspect ratio.</small>

  <label class="chk"><input type="checkbox" name="keep_aspect" checked> Maintain aspect ratio (Fit mode)</label>

  <label>Quality: <span id="qv">80</span></label>
  <input type="range" name="quality" min="1" max="100" value="80" id="q" style="width:100%">
  <label class="chk"><input type="checkbox" name="lossless" id="ll"> Lossless WEBP</label>

  <button id="go" type="submit">Convert</button>
 </form>
 <div id="msg"></div>
</div>
<script>
const $=id=>document.getElementById(id), file=$('file'), drop=$('drop');
drop.onclick=()=>file.click();
file.onchange=()=>$('fname').textContent=file.files[0]?.name||'No file selected';
['dragover','dragenter'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.add('on')}));
['dragleave','drop'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.remove('on')}));
drop.addEventListener('drop',ev=>{file.files=ev.dataTransfer.files;file.onchange()});
$('q').oninput=e=>$('qv').textContent=e.target.value;
$('mode').onchange=e=>$('size').style.opacity=e.target.value==='original'?.4:1;
$('mode').onchange({target:$('mode')});
$('f').onsubmit=async e=>{
 e.preventDefault(); const m=$('msg'), b=$('go');
 if(!file.files[0]){m.className='err';m.textContent='Choose a zip file first.';return}
 b.disabled=true;b.textContent='Converting...';m.className='';m.textContent='';
 try{
  const r=await fetch('/convert',{method:'POST',body:new FormData($('f'))});
  if(!r.ok){const j=await r.json();throw new Error(j.error||'Failed')}
  const blob=await r.blob(), a=document.createElement('a');
  a.href=URL.createObjectURL(blob);a.download='converted_webp.zip';a.click();
  m.className='ok';m.textContent=`Done: ${r.headers.get('X-Converted')} converted, ${r.headers.get('X-Failed')} failed.`;
 }catch(err){m.className='err';m.textContent=err.message}
 b.disabled=false;b.textContent='Convert';
};
</script></body></html>"""


@app.get("/")
def index():
    return render_template_string(PAGE, max=MAX_IMAGES)


if __name__ == "__main__":
    app.run(debug=False, port=5000)
