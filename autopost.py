"""
Meesho affiliate -> Instagram auto-poster (7Hub)

Each run:
  1. Reads your product list from a public Google Sheet (CSV link)
  2. Picks the best product not posted yet (highest earning per sale = price x commission %)
  3. Makes a Reel (9:16 video) or an image post (4:5), alternating
  4. Writes the caption (description, price, DM keyword, hashtags, #ad disclosure)
  5. Uploads the media to your Hostinger hosting by FTP (Instagram needs a public URL)
  6. Publishes it through the official Instagram API
  7. Saves what was posted in posted.json so nothing is posted twice

Settings come from environment variables (GitHub Secrets). See SETUP_GUIDE.md.
Run locally without posting:  DRY_RUN=1 python autopost.py
"""

import csv
import io
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from ftplib import FTP, FTP_TLS
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "posted.json"
OUT_DIR = ROOT / "output"
IST = timezone(timedelta(hours=5, minutes=30))

# ---------- settings ----------
def env(name, default=None, required=False):
    v = os.environ.get(name, default)
    if required and not v:
        sys.exit(f"Missing setting: {name} (add it in GitHub > Settings > Secrets and variables > Actions)")
    return v

DRY_RUN = env("DRY_RUN", "0") == "1"
SHEET_CSV_URL = env("SHEET_CSV_URL")
LOCAL_CSV = env("LOCAL_CSV")                      # for testing with a local file
DM_KEYWORD = env("DM_KEYWORD", "LINK").upper()
FORMAT_MODE = env("FORMAT_MODE", "alternate")     # alternate | reel | image
REPOST_AFTER_DAYS = int(env("REPOST_AFTER_DAYS", "45"))
GRAPH_HOST = env("GRAPH_HOST", "https://graph.instagram.com")
GRAPH_VERSION = env("GRAPH_VERSION", "v25.0")
BRAND_COLOR = env("BRAND_COLOR", "#7B2CBF")
MUSIC = env("MUSIC", "auto").lower()               # auto (Instagram trending, else own tracks) | local | instagram | none
MUSIC_DIR = ROOT / "assets" / "music"
REEL_STYLE = env("REEL_STYLE", "warm")            # warm (wooden wall, cut-out) | full (StyleSakhi-like) | card (old)
PREVIEW_UPLOAD = env("PREVIEW_UPLOAD", "1") == "1"  # in test runs, upload a preview copy to Hostinger
MUSIC_QUERY = env("MUSIC_QUERY", "")               # empty = Instagram's trending music

FONT_DIRS = [str(ROOT / "assets"), "/usr/share/fonts/truetype/dejavu"]
def font(size, bold=True):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for d in FONT_DIRS:
        p = Path(d) / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}

# ---------- 1. products ----------
def load_products():
    if LOCAL_CSV:
        text = Path(LOCAL_CSV).read_text(encoding="utf-8")
    else:
        if not SHEET_CSV_URL:
            sys.exit("Missing setting: SHEET_CSV_URL")
        r = requests.get(SHEET_CSV_URL, timeout=30)
        r.raise_for_status()
        text = r.content.decode("utf-8-sig")
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        if not row.get("product_name") or not row.get("affiliate_link"):
            continue
        if row.get("active", "yes").lower() in ("no", "n", "0", "false"):
            continue
        rows.append(row)
    return rows

def num(s, default=0.0):
    m = re.search(r"[\d.]+", (s or "").replace(",", ""))
    return float(m.group()) if m else default

def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"posts": []}

def pick_product(products, state):
    now = datetime.now(IST)
    recent = {}
    for p in state["posts"]:
        recent[p["key"]] = datetime.fromisoformat(p["time"])
    def key(p):
        return p.get("affiliate_link")
    fresh = [p for p in products
             if key(p) not in recent or now - recent[key(p)] > timedelta(days=REPOST_AFTER_DAYS)]
    if not fresh:
        if DRY_RUN and products:   # test runs can re-use an already posted product for a preview
            fresh = list(products)
        else:
            return None
    # earning per sale = price x commission%. Priority column (1-5) can boost a product.
    def score(p):
        return num(p.get("price")) * num(p.get("commission_percent")) / 100 * (1 + num(p.get("priority"), 0) / 5)
    fresh.sort(key=score, reverse=True)
    return fresh

# ---------- 2. images ----------
def find_og_image(url):
    try:
        html = requests.get(url, headers=UA, timeout=20).text
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', html)
        return [m.group(1)] if m else []
    except Exception:
        return []

# ---------- people filter: only photos WITHOUT a person/model ----------
NO_PEOPLE = env("NO_PEOPLE", "1") == "1"
MODEL_DIR = ROOT / "assets" / "models"
MODEL_URLS = {
    "deploy.prototxt": "https://raw.githubusercontent.com/chuanqi305/MobileNet-SSD/master/deploy.prototxt",
    "mobilenet.caffemodel": "https://raw.githubusercontent.com/chuanqi305/MobileNet-SSD/master/mobilenet_iter_73000.caffemodel",
}
_detector = None

def person_detector():
    global _detector
    if _detector is None:
        import cv2
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        for name, url in MODEL_URLS.items():
            f = MODEL_DIR / name
            if not f.exists() or f.stat().st_size < 1000:
                f.write_bytes(requests.get(url, timeout=120).content)
        net = cv2.dnn.readNetFromCaffe(str(MODEL_DIR / "deploy.prototxt"), str(MODEL_DIR / "mobilenet.caffemodel"))
        face = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        _detector = (cv2, net, face)
    return _detector

def has_person(path):
    """True if the photo shows a person (model, face, body). Errs on the safe side."""
    cv2, net, face = person_detector()
    img = cv2.imread(str(path))
    if img is None:
        return True
    h, w = img.shape[:2]
    best = 0.0
    # whole photo + top/bottom halves (catches cropped models)
    for crop in (img, img[: h // 2 + h // 6], img[h // 2 - h // 6:]):
        blob = cv2.dnn.blobFromImage(cv2.resize(crop, (300, 300)), 0.007843, (300, 300), 127.5)
        net.setInput(blob)
        det = net.forward()
        for i in range(det.shape[2]):
            if int(det[0, 0, i, 1]) == 15:  # class 15 = person
                best = max(best, float(det[0, 0, i, 2]))
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    faces = face.detectMultiScale(gray, 1.1, 6, minSize=(max(24, w // 20), max(24, w // 20)))
    return best >= 0.30 or len(faces) > 0, best, len(faces)

def get_images(p, workdir):
    urls = [p.get(f"image_url_{i}") for i in range(1, 6) if p.get(f"image_url_{i}")]
    if not urls and p.get("meesho_url"):
        urls = find_og_image(p["meesho_url"])
    imgs = []
    for i, u in enumerate(urls):
        try:
            if u.startswith("http"):
                r = requests.get(u, headers=UA, timeout=30)
                r.raise_for_status()
                im = Image.open(io.BytesIO(r.content))
            else:
                im = Image.open(ROOT / u)
            im = im.convert("RGB")
            path = workdir / f"src_{i}.jpg"
            im.save(path, quality=95)
            imgs.append(path)
        except Exception as e:
            print(f"  could not load image {u}: {e}")
    if NO_PEOPLE and imgs and (p.get("photos_checked") or "").strip().lower() in ("yes", "y", "ok"):
        print("  photos_checked = yes in the sheet: a person already checked these photos, using them.")
    elif NO_PEOPLE and imgs:
        clean = []
        for path in imgs:
            person, score, faces = has_person(path)
            print(f"  photo {path.name}: {'PERSON - skipped' if person else 'ok, no person'} (person {score:.2f}, faces {faces})")
            if not person:
                clean.append(path)
        imgs = clean
        if not imgs:
            raise NoCleanImages("every photo shows a person")
    if not imgs:
        raise RuntimeError("No product image found. Add image_url_1 in the sheet for this product.")
    return imgs

class NoCleanImages(Exception):
    pass

# ---------- 3. design ----------
def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def wrap(draw, text, fnt, max_w, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while draw.textlength(lines[-1] + "...", font=fnt) > max_w:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "..."
    return lines

def background(src, W, H, box_h):
    """Blurred, darkened copy of the photo as background, sharp product on top (never cropped)."""
    im = Image.open(src)
    bg = im.copy()
    s = max(W / bg.width, H / bg.height)
    bg = bg.resize((int(bg.width * s) + 1, int(bg.height * s) + 1))
    bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
    bg = bg.filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (15, 10, 25)), 0.45)
    fg = im.copy()
    fg.thumbnail((int(W * 0.88), box_h))
    radius = 28
    mask = Image.new("L", fg.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fg.width, fg.height), radius, fill=255)
    return bg, fg, mask

def price_line(p):
    price, mrp = num(p.get("price")), num(p.get("mrp"))
    parts = [f"₹{int(price)}" if price else ""]
    off = int(round((1 - price / mrp) * 100)) if price and mrp > price else 0
    return parts[0], (f"₹{int(mrp)}" if off else ""), off

def draw_info(draw, p, W, y_top, scale=1.0):
    """Name, price, 'Available on Meesho', DM prompt. Returns bottom y."""
    brand = hex_rgb(BRAND_COLOR)
    pad = int(60 * scale)
    f_name = font(int(54 * scale))
    f_price = font(int(84 * scale))
    f_mrp = font(int(46 * scale), bold=False)
    f_tag = font(int(36 * scale))
    y = y_top
    for line in wrap(draw, p["product_name"], f_name, W - 2 * pad, 2):
        draw.text((pad, y), line, font=f_name, fill="white")
        y += int(66 * scale)
    y += int(10 * scale)
    price, mrp, off = price_line(p)
    if price:
        draw.text((pad, y), price, font=f_price, fill="white")
        x = pad + draw.textlength(price, font=f_price) + int(24 * scale)
        if mrp:
            my = y + int(28 * scale)
            draw.text((x, my), mrp, font=f_mrp, fill=(200, 200, 200))
            mw = draw.textlength(mrp, font=f_mrp)
            draw.line((x, my + int(28 * scale), x + mw, my + int(28 * scale)), fill=(200, 200, 200), width=3)
            x += mw + int(20 * scale)
            badge = f"{off}% OFF"
            bw = draw.textlength(badge, font=f_tag) + int(36 * scale)
            draw.rounded_rectangle((x, my - int(6 * scale), x + bw, my + int(52 * scale)), int(14 * scale), fill=(34, 170, 90))
            draw.text((x + int(18 * scale), my + int(2 * scale)), badge, font=f_tag, fill="white")
        y += int(108 * scale)
    # "Available on Meesho" pill (text only - no Meesho logo, to respect their trademark)
    tag = "Available on Meesho"
    tw = draw.textlength(tag, font=f_tag) + int(48 * scale)
    draw.rounded_rectangle((pad, y, pad + tw, y + int(64 * scale)), int(32 * scale), fill=brand)
    draw.text((pad + int(24 * scale), y + int(12 * scale)), tag, font=f_tag, fill="white")
    y += int(90 * scale)
    cta = f'Comment "{DM_KEYWORD}" to get the link in DM'
    draw.rounded_rectangle((pad, y, W - pad, y + int(86 * scale)), int(20 * scale), fill="white")
    f_cta = font(int(38 * scale))
    cw = draw.textlength(cta, font=f_cta)
    draw.text(((W - cw) / 2, y + int(22 * scale)), cta, font=f_cta, fill=brand)
    y += int(100 * scale)
    draw.text((pad, y), "#ad  Affiliate link - I may earn a commission", font=font(int(26 * scale), False), fill=(210, 210, 210))
    return y + int(40 * scale)

def make_image_post(p, imgs, out):
    W, H = 1080, 1350
    bg, fg, mask = background(imgs[0], W, H, 760)
    canvas = bg.copy()
    canvas.paste(fg, ((W - fg.width) // 2, 50 + (760 - fg.height) // 2), mask)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shade).rectangle((0, 830, W, H), fill=(10, 6, 20, 200))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), shade).convert("RGB")
    d = ImageDraw.Draw(canvas)
    draw_info(d, p, W, 850, scale=0.82)
    canvas.save(out, quality=92)
    return out

def pick_local_music():
    if MUSIC not in ("local", "auto") or not MUSIC_DIR.exists():
        return None
    files = [f for f in MUSIC_DIR.iterdir() if f.suffix.lower() in (".mp3", ".m4a", ".aac", ".wav", ".ogg")]
    return random.choice(files) if files else None

def make_reel(p, imgs, out, workdir):
    """9:16 reel: each photo slowly zooms (4s), crossfades, info panel stays on screen."""
    W, H, FPS, SEC = 1080, 1920, 30, 4
    imgs = (imgs * 3)[:max(3, min(len(imgs), 5))] if len(imgs) < 3 else imgs[:5]
    slides = []
    for i, src in enumerate(imgs):
        bg, fg, mask = background(src, W, H, 900)
        bg.paste(fg, ((W - fg.width) // 2, 170 + (900 - fg.height) // 2), mask)
        sp = workdir / f"slide_{i}.jpg"
        bg.save(sp, quality=93)
        slides.append(sp)
    # transparent text layer drawn once
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rectangle((0, 1100, W, H), fill=(10, 6, 20, 200))
    hook = random.choice(["Steal deal alert", "Trending on Meesho", "Under budget find", "Worth every rupee"])
    f_hook = font(56)
    hw = d.textlength(hook.upper(), font=f_hook) + 60
    d.rounded_rectangle(((W - hw) / 2, 50, (W + hw) / 2, 140), 45, fill=hex_rgb(BRAND_COLOR) + (255,))
    d.text(((W - hw) / 2 + 30, 66), hook.upper(), font=f_hook, fill="white")
    draw_info(d, p, W, 1130, scale=1.0)  # stays above Instagram's caption area
    ovp = workdir / "overlay.png"
    ov.save(ovp)

    n = len(slides)
    frames = SEC * FPS
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for s in slides:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", str(SEC), "-i", str(s)]
    dur = SEC * n - (n - 1) * 0.5
    track = pick_local_music()
    cmd += ["-i", str(ovp)]
    if track:
        print(f"Music: {track.name}")
        cmd += ["-stream_loop", "-1", "-ss", str(random.choice([0, 4, 8])), "-i", str(track)]
    else:
        cmd += ["-f", "lavfi", "-t", str(dur + 0.1), "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    parts = []
    for i in range(n):
        z_in = i % 2 == 0
        zexpr = f"1+0.08*on/{frames}" if z_in else f"1.08-0.08*on/{frames}"
        parts.append(f"[{i}:v]scale={W*2}:{H*2},zoompan=z='{zexpr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                     f":d={frames}:s={W}x{H}:fps={FPS},format=yuv420p[v{i}]")
    last, offset = "v0", 0.0
    for i in range(1, n):
        offset += SEC - 0.5
        parts.append(f"[{last}][v{i}]xfade=transition=fade:duration=0.5:offset={offset:.2f}[x{i}]")
        last = f"x{i}"
    parts.append(f"[{last}][{n}:v]overlay=0:0,format=yuv420p[vout]")
    parts.append(f"[{n + 1}:a]atrim=0:{dur:.2f},asetpts=PTS-STARTPTS,volume=0.8,"
                 f"afade=t=in:d=0.4,afade=t=out:st={dur - 1.5:.2f}:d=1.5[aout]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "128k", "-t", f"{dur:.2f}", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out

def cover(src, W, H, focus_y=0.38):
    """Fill the whole frame with the photo (crop, never letterbox). focus_y keeps faces/top of outfit in view."""
    im = Image.open(src).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * s + 0.5), int(im.height * s + 0.5)), Image.LANCZOS)
    x = (im.width - W) // 2
    y = int(max(0, min(im.height - H, im.height * focus_y - H * focus_y)))
    return im.crop((x, y, x + W, y + H))

def outline_text(d, xy, text, fnt, fill="white", stroke=6, anchor="mm"):
    d.text(xy, text, font=fnt, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=(0, 0, 0, 230))

def make_reel_full(p, imgs, out, workdir):
    """StyleSakhi-style reel: full-screen photos, quick cuts with slow zoom/pan, one short price line, small comment sticker."""
    W, H, FPS, SEC, XF = 1080, 1920, 30, 2.6, 0.3
    imgs = imgs[:4]
    while len(imgs) < 3:
        imgs = imgs + imgs[:1]
    slides = []
    for i, src in enumerate(imgs):
        sp = workdir / f"full_{i}.jpg"
        cover(src, W, H).save(sp, quality=94)
        slides.append(sp)
    # text layer (drawn once)
    price, mrp, off = price_line(p)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    grad = Image.new("L", (1, 520))
    for yy in range(520):
        grad.putpixel((0, yy), int(150 * (1 - yy / 520) ** 1.6))
    ov.paste(Image.new("RGBA", (W, 520), (0, 0, 0, 255)), (0, 0), grad.resize((W, 520)))
    top = "MEESHO FIND"
    f_top = font(46)
    tw = d.textlength(top, font=f_top) + 64
    d.rounded_rectangle(((W - tw) / 2, 120, (W + tw) / 2, 196), 38, fill=hex_rgb(BRAND_COLOR) + (255,))
    d.text((W / 2, 158), top, font=f_top, fill="white", anchor="mm")
    if price:
        outline_text(d, (W / 2, 300), f"Only {price}", font(104))
        if off >= 30:
            badge = f"{off}% OFF"
            f_b = font(44)
            bw = d.textlength(badge, font=f_b) + 48
            d.rounded_rectangle(((W - bw) / 2, 380, (W + bw) / 2, 446), 33, fill=(34, 170, 90, 255))
            d.text((W / 2, 413), badge, font=f_b, fill="white", anchor="mm")
    d.text((W - 40, 60), "#ad", font=font(30, False), fill=(255, 255, 255, 200), anchor="ra")
    # comment sticker (fades in after a moment)
    st = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st)
    msg = f'Comment "{DM_KEYWORD}" for link'
    f_msg = font(50)
    mw = sd.textlength(msg, font=f_msg) + 80
    x0, y0 = (W - mw) / 2, 1330
    sd.rounded_rectangle((x0 + 6, y0 + 8, x0 + mw + 6, y0 + 104), 52, fill=(0, 0, 0, 90))
    sd.rounded_rectangle((x0, y0, x0 + mw, y0 + 96), 52, fill=(255, 255, 255, 245))
    sd.text((W / 2, y0 + 48), msg, font=f_msg, fill=hex_rgb(BRAND_COLOR), anchor="mm")
    ovp, stp = workdir / "full_overlay.png", workdir / "full_sticker.png"
    ov.save(ovp); st.save(stp)

    n = len(slides)
    frames = int(SEC * FPS)
    dur = SEC * n - (n - 1) * XF
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for sp in slides:
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", str(SEC), "-i", str(sp)]
    cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.2f}", "-i", str(ovp),
            "-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.2f}", "-i", str(stp)]
    track = pick_local_music()
    if track:
        print(f"Music: {track.name}")
        cmd += ["-stream_loop", "-1", "-ss", str(random.choice([0, 4, 8])), "-i", str(track)]
    else:
        cmd += ["-f", "lavfi", "-t", f"{dur + 0.1:.2f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    moves = [  # zoom in, slow pan down, zoom out
        ("1+0.10*on/{f}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
        ("1.10", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*0.15+(ih-ih/zoom)*0.7*on/{f}"),
        ("1.10-0.10*on/{f}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    ]
    parts = []
    for i in range(n):
        z, x, y = [m.format(f=frames) for m in moves[i % 3]]
        parts.append(f"[{i}:v]scale={W*2}:{H*2},zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS},"
                     f"format=yuv420p[v{i}]")
    last, offset = "v0", 0.0
    for i in range(1, n):
        offset += SEC - XF
        parts.append(f"[{last}][v{i}]xfade=transition=fade:duration={XF}:offset={offset:.2f}[x{i}]")
        last = f"x{i}"
    parts.append(f"[{n + 1}:v]format=rgba,fade=t=in:st=0.8:d=0.4:alpha=1[stk]")
    parts.append(f"[{last}][{n}:v]overlay=0:0[o1];[o1][stk]overlay=0:0,format=yuv420p[vout]")
    parts.append(f"[{n + 2}:a]atrim=0:{dur:.2f},asetpts=PTS-STARTPTS,volume=0.8,"
                 f"afade=t=in:d=0.3,afade=t=out:st={dur - 1.2:.2f}:d=1.2[aout]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "128k", "-t", f"{dur:.2f}", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out

# ---------- warm style: product cut-out on a sunlit wooden wall ----------
SEG_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx"
_seg = None

def cutout(path):
    """Return RGBA product cut-out, or None if the background could not be removed cleanly."""
    global _seg
    import numpy as np
    try:
        import onnxruntime as ort
    except Exception:
        return None
    f = MODEL_DIR / "u2net.onnx"
    if not f.exists() or f.stat().st_size < 1_000_000:
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        f.write_bytes(requests.get(SEG_URL, timeout=300).content)
    if _seg is None:
        _seg = ort.InferenceSession(str(f), providers=["CPUExecutionProvider"])
    im = Image.open(path).convert("RGB")
    x = np.asarray(im.resize((320, 320), Image.LANCZOS)).astype(np.float32) / 255.0
    x = (x - np.array([0.485, 0.456, 0.406])) / np.array([0.229, 0.224, 0.225])
    x = x.transpose(2, 0, 1)[None].astype(np.float32)
    pred = _seg.run(None, {_seg.get_inputs()[0].name: x})[0][0, 0]
    pred = (pred - pred.min()) / max(1e-6, pred.max() - pred.min())
    mask = Image.fromarray((pred * 255).astype("uint8")).resize(im.size, Image.LANCZOS)
    m = np.asarray(mask)
    frac = (m > 128).mean()
    if frac < 0.06 or frac > 0.93:
        return None
    rgba = im.copy(); rgba.putalpha(mask)
    bbox = mask.point(lambda v: 255 if v > 40 else 0).getbbox()
    return rgba.crop(bbox) if bbox else None

def wood_wall(W, H, seed=0):
    import numpy as np, cv2
    rng = np.random.default_rng(seed)
    base = np.zeros((H, W, 3), np.float32)
    plank_w = W // 4
    for i in range(5):
        tone = rng.uniform(0.85, 1.08)
        c = np.array([214, 120, 44], np.float32) * tone   # warm amber (RGB)
        x0, x1 = i * plank_w, min(W, (i + 1) * plank_w)
        base[:, x0:x1] = c
    grain = rng.normal(0, 1, (H // 8, W // 2)).astype(np.float32)
    grain = cv2.resize(cv2.GaussianBlur(grain, (0, 0), sigmaX=1, sigmaY=12), (W, H))
    base *= (1 + 0.06 * grain[..., None])
    for i in range(1, 5):                                  # dark seams between planks
        x = i * plank_w
        base[:, max(0, x - 3):x + 3] *= 0.45
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    base *= (1.05 - 0.35 * yy)                             # darker toward the bottom
    xx = np.linspace(-1, 1, W, dtype=np.float32)[None, :, None]
    base *= (1 - 0.25 * xx ** 2)                           # side vignette
    return np.clip(base, 0, 255).astype(np.uint8)

def light_shafts(W, H):
    """Diagonal sunlight stripes (float 0..1), drawn at quarter size, a bit larger than the frame so it can drift."""
    import numpy as np, cv2
    w, h = (W + 400) // 4, (H + 400) // 4
    m = np.zeros((h, w), np.float32)
    for k, (cx, wd, a) in enumerate([(0.62, 26, 1.0), (0.74, 14, 0.7), (0.84, 34, 0.9), (0.95, 12, 0.6)]):
        pts = np.array([[cx * w - h * 0.55, h], [cx * w - h * 0.55 + wd, h], [cx * w + wd, 0], [cx * w, 0]], np.int32)
        cv2.fillPoly(m, [pts], a)
    m = cv2.GaussianBlur(m, (0, 0), 6)
    return cv2.resize(m, (W + 400, H + 400))

def make_reel_warm(p, imgs, out, workdir):
    """Product on a warm wooden wall with sunlight: slow zoom + gentle sway, crossfades, price/offer/LINK on top."""
    import numpy as np, cv2
    W, H, FPS, SEC, XF = 1080, 1920, 30, 2.8, 0.35
    pieces = []
    for src in imgs[:4]:
        c = cutout(src)
        pieces.append(("cut", c) if c is not None else ("card", Image.open(src).convert("RGB")))
    if not any(k == "cut" for k, _ in pieces):
        print("  (background could not be removed; using photo cards on the wooden wall)")
    while len(pieces) < 3:
        pieces = pieces + pieces[:1]
    wall = wood_wall(W, H, seed=random.randint(0, 999))
    shafts = light_shafts(W, H)
    # pre-build each slide's product layer (RGBA, frame size) + its shadow
    layers = []
    for kind, im in pieces:
        bw, bh = (int(W * 0.82), int(H * 0.56)) if kind == "card" else (int(W * 0.86), int(H * 0.60))
        r = min(bw / im.width, bh / im.height)
        im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
        if kind == "card":
            m = Image.new("L", im.size, 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, im.width - 1, im.height - 1], 28, fill=255)
            im.putalpha(m)
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        x0, y0 = (W - im.width) // 2, int(H * 0.53 - im.height / 2)
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.paste(Image.new("RGBA", im.size, (40, 15, 0, 150)), (x0 + 28, y0 + 36), im.getchannel("A"))
        sh = sh.filter(ImageFilter.GaussianBlur(22))
        lay = Image.alpha_composite(sh, lay)
        lay.paste(im, (x0, y0), im)
        layers.append(np.asarray(lay))
    # text overlay (drawn once)
    price, mrp, off = price_line(p)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    grad = Image.new("L", (1, 480))
    for yy in range(480):
        grad.putpixel((0, yy), int(130 * (1 - yy / 480) ** 1.6))
    ov.paste(Image.new("RGBA", (W, 480), (20, 8, 0, 255)), (0, 0), grad.resize((W, 480)))
    if price:
        outline_text(d, (W / 2, 220), f"Only {price}", font(104))
        if off >= 30:
            badge = f"{off}% OFF"; f_b = font(44)
            bw = d.textlength(badge, font=f_b) + 48
            d.rounded_rectangle(((W - bw) / 2, 300, (W + bw) / 2, 366), 33, fill=(34, 170, 90, 255))
            d.text((W / 2, 333), badge, font=f_b, fill="white", anchor="mm")
    d.text((W - 40, 60), "#ad", font=font(30, False), fill=(255, 255, 255, 200), anchor="ra")
    # store name (plain text, no logo)
    store = env("STORE_LABEL", "Available on Meesho"); f_s = font(40)
    sw = d.textlength(store, font=f_s) + 56
    d.rounded_rectangle(((W - sw) / 2, 1470, (W + sw) / 2, 1534), 32, fill=(84, 0, 92, 225))
    d.text((W / 2, 1502), store, font=f_s, fill="white", anchor="mm")
    msg = f'Comment "{DM_KEYWORD}" for link'; f_msg = font(50)
    mw = d.textlength(msg, font=f_msg) + 80; x0, y0 = (W - mw) / 2, 1560
    st = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(st)
    sd.rounded_rectangle((x0 + 6, y0 + 8, x0 + mw + 6, y0 + 104), 52, fill=(0, 0, 0, 90))
    sd.rounded_rectangle((x0, y0, x0 + mw, y0 + 96), 52, fill=(255, 255, 255, 245))
    sd.text((W / 2, y0 + 48), msg, font=f_msg, fill=hex_rgb(BRAND_COLOR), anchor="mm")
    ov_a = np.asarray(ov); st_a = np.asarray(st)

    def blend(dst, rgba, k=1.0):
        a = rgba[..., 3:4].astype(np.float32) * (k / 255.0)
        return (dst * (1 - a) + rgba[..., :3] * a)

    n = len(layers); dur = SEC * n - (n - 1) * XF; total = int(dur * FPS)
    raw = workdir / "warm_video.mp4"
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                             "-pix_fmt", "yuv420p", str(raw)], stdin=subprocess.PIPE)
    step = SEC - XF
    for fi in range(total):
        t = fi / FPS
        # sunlight drifts slowly and breathes a little
        ox = int(200 + 120 * math.sin(t / 3.0)); oy = int(200 - 80 * t / max(dur, 1))
        sl = shafts[oy:oy + H, ox:ox + W] * (0.32 + 0.05 * math.sin(t * 1.7))
        frame = wall.astype(np.float32) * (1 + sl[..., None] * 0.9) + sl[..., None] * 60
        for i in range(n):
            t0 = i * step; lt = t - t0
            if lt < 0 or lt > SEC:
                continue
            k = 1.0
            if i > 0 and lt < XF: k = lt / XF
            if i < n - 1 and lt > SEC - XF: k = min(k, (SEC - lt) / XF)
            u = lt / SEC
            sc = 1.0 + 0.07 * u if i % 2 == 0 else 1.07 - 0.07 * u
            ang = 1.3 * math.sin(lt * 1.6 + i)
            M = cv2.getRotationMatrix2D((W / 2, H * 0.4), ang, sc)
            M[1, 2] += 10 * math.sin(lt * 2.1 + i)
            lay = cv2.warpAffine(layers[i], M, (W, H), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
            frame = blend(frame, lay, k)
        frame = blend(frame, ov_a)
        if t > 0.8:
            frame = blend(frame, st_a, min(1.0, (t - 0.8) / 0.4))
        proc.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
    proc.stdin.close(); proc.wait()
    if proc.returncode:
        raise RuntimeError("ffmpeg failed while making the warm reel")
    # add music
    track = pick_local_music()
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw)]
    if track:
        print(f"Music: {track.name}")
        cmd += ["-stream_loop", "-1", "-ss", str(random.choice([0, 4, 8])), "-i", str(track),
                "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                "-af", f"volume=0.8,afade=t=in:d=0.3,afade=t=out:st={dur - 1.2:.2f}:d=1.2", "-c:a", "aac", "-b:a", "128k"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100", "-map", "0:v", "-map", "1:a",
                "-c:v", "copy", "-c:a", "aac"]
    cmd += ["-t", f"{dur:.2f}", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out

# ---------- 4. caption ----------
HASHTAGS = {
    "fashion": "#meeshofinds #kurti #ethnicwear #fashionindia #outfitideas",
    "saree": "#saree #sareelove #ethnicwear #meeshofinds #sareefashion",
    "men": "#mensfashion #menswear #meeshofinds #mensstyle #indianfashion",
    "home": "#homedecor #kitchenhacks #homeessentials #meeshofinds #budgethome",
    "kitchen": "#kitchenhacks #kitchenessentials #homeessentials #meeshofinds",
    "beauty": "#beauty #skincare #makeup #meeshofinds #beautyfinds",
    "jewellery": "#jewellery #earrings #fashionjewellery #meeshofinds",
    "kids": "#kidswear #kidsfashion #meeshofinds #momlife",
}
BASE_TAGS = "#meesho #meeshohaul #budgetshopping #onlineshopping #dealsoftheday"

def make_caption(p):
    price, mrp, off = price_line(p)
    hooks = ["This one is a steal!", "Found this gem on Meesho", "Budget find of the day",
             "You'll want this one", "Can't believe the price on this"]
    lines = [random.choice(hooks), "", p["product_name"] + " - available on Meesho"]
    if p.get("description"):
        lines += ["", p["description"]]
    if price:
        lines += ["", f"Price: {price}" + (f" (MRP {mrp}, {off}% off)" if off else "")]
    lines += ["", f'Comment "{DM_KEYWORD}" and I\'ll send you the link in DM',
              "Link also in bio",
              "", "Price can change on Meesho. Check before you buy.",
              "#ad | Affiliate link: I may earn a commission if you buy, at no extra cost to you.", ""]
    cat = (p.get("category") or "").lower()
    tags = next((v for k, v in HASHTAGS.items() if k in cat), "")
    lines.append((tags + " " + BASE_TAGS).strip())
    return "\n".join(lines)[:2150]

# ---------- 5. upload to Hostinger ----------
def upload(local_path):
    host = env("FTP_HOST", required=True)
    user, pw = env("FTP_USER", required=True), env("FTP_PASS", required=True)
    remote_dir = env("FTP_DIR", ".")
    base = env("PUBLIC_BASE_URL", required=True).rstrip("/")
    try:
        ftp = FTP_TLS(host, timeout=60); ftp.login(user, pw); ftp.prot_p()
    except Exception:
        ftp = FTP(host, timeout=60); ftp.login(user, pw)
    for part in [x for x in remote_dir.strip("/").split("/") if x not in ("", ".")]:
        try:
            ftp.cwd(part)
        except Exception:
            ftp.mkd(part); ftp.cwd(part)
    name = Path(local_path).name
    with open(local_path, "rb") as f:
        ftp.storbinary(f"STOR {name}", f)
    ftp.quit()
    url = f"{base}/{name}"
    # make sure Instagram will be able to fetch it
    for _ in range(5):
        if requests.head(url, timeout=20).status_code == 200:
            return url
        time.sleep(3)
    raise RuntimeError(f"Uploaded but not reachable at {url}. Check PUBLIC_BASE_URL / FTP_DIR.")

# ---------- 6. publish ----------
def graph(method, path, token=None, **params):
    token = token or env("IG_ACCESS_TOKEN", required=True)
    params["access_token"] = token
    url = f"{GRAPH_HOST}/{GRAPH_VERSION}/{path}"
    r = requests.request(method, url, params=params, timeout=60)
    data = r.json()
    if "error" in data:
        raise RuntimeError(f"Instagram API error: {data['error'].get('message')}")
    return data

MUSIC_TOKEN = os.environ.get("IG_MUSIC_TOKEN") or None   # Facebook Login token, used only for trending music

def find_music():
    """Pick a track from Instagram's licensed music (Instagram Audio API). Returns (id, label) or (None, reason)."""
    if MUSIC not in ("instagram", "auto"):
        return None, "music off"
    ig = env("IG_USER_ID", required=True)
    try:
        params = {"audio_type": "music", "user_id": ig}
        if MUSIC_QUERY:
            params["search_query"] = random.choice([q.strip() for q in MUSIC_QUERY.split(",") if q.strip()])
        resp = graph("GET", "ig_audio", token=MUSIC_TOKEN, **params)
        data = resp.get("audio") or resp.get("data") or []
        # skip very short clips (under 15s) so the reel never runs out of music
        data = [t for t in data if (t.get("duration_in_ms") or 60000) >= 15000] or data
        if not data:
            return None, "no tracks returned"
        t = None
        if MUSIC_QUERY:
            # use the exact song asked for: its title must contain the words searched for
            words = [w for w in params["search_query"].lower().split() if len(w) > 2]
            hits = [x for x in data if all(w in (x.get("title", "") + " " + x.get("display_artist", "")).lower() for w in words)]
            if hits:
                t = hits[0]
            else:
                print(f"Song '{params['search_query']}' not found in Instagram music; using trending instead")
                params.pop("search_query")
                resp = graph("GET", "ig_audio", token=MUSIC_TOKEN, **params)
                data = [x for x in (resp.get("audio") or resp.get("data") or []) if (x.get("duration_in_ms") or 60000) >= 15000]
                if not data:
                    return None, "no tracks returned"
        if t is None:
            t = random.choice(data[:10])
        label = f"{t.get('title', '?')} - {t.get('display_artist', t.get('artist_name', ''))}".strip(" -")
        return (t.get("audio_id") or t.get("id")), label
    except Exception as e:
        return None, f"music not available: {e}"

def publish(media_url, caption, is_reel):
    ig = env("IG_USER_ID", required=True)
    if is_reel:
        base = dict(media_type="REELS", video_url=media_url, caption=caption, share_to_feed="true")
        audio_id, label = find_music()
        if audio_id:
            try:
                c = graph("POST", f"{ig}/media", token=MUSIC_TOKEN, **base, audio_configuration=json.dumps(
                    {"audio_id": audio_id, "audio_volume": 100, "video_volume": 1}))
                result = finish_publish(ig, c["id"], MUSIC_TOKEN)
                print(f"Instagram music: {label}")
                return result
            except Exception as e:
                print(f"Could not post with Instagram music ({e}); posting with the track inside the video.")
        else:
            print(f"Instagram music: none ({label}); using the track inside the video")
        c = graph("POST", f"{ig}/media", **base)
    else:
        c = graph("POST", f"{ig}/media", image_url=media_url, caption=caption)
    return finish_publish(ig, c["id"], None)

def finish_publish(ig, cid, token):
    for _ in range(60):  # wait up to ~10 min for Instagram to process
        st = graph("GET", cid, token=token, fields="status_code,status").get("status_code")
        if st == "FINISHED":
            break
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the media ({st}).")
        time.sleep(10)
    res = graph("POST", f"{ig}/media_publish", token=token, creation_id=cid)
    link = graph("GET", res["id"], token=token, fields="permalink").get("permalink", "")
    return res["id"], link

# ---------- main ----------
MIN_GAP_HOURS = float(env("MIN_GAP_HOURS", "1.5"))

def main():
    state = load_state()
    # A late scheduled run must not post right after another post (e.g. a manual one).
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and state["posts"] and not DRY_RUN:
        last = max(datetime.fromisoformat(x["time"]) for x in state["posts"])
        gap = (datetime.now(IST) - last).total_seconds() / 3600
        if gap < MIN_GAP_HOURS:
            print(f"Last post was {gap:.1f} h ago (less than {MIN_GAP_HOURS:g} h). Skipping this scheduled post.")
            return
    products = load_products()
    print(f"{len(products)} active products in sheet")
    skipped = set(state.get("skipped_people", []))
    force = (env("FORCE_PRODUCT", "") or "").strip()
    if force:   # re-post one chosen product (name or link), even if posted before
        ranked = [x for x in products if force.lower() in (x.get("affiliate_link", "") + " " + x.get("meesho_url", "") + " " + x.get("product_name", "")).lower()]
        print(f"Re-posting chosen product: {force} ({len(ranked)} match)")
    else:
        ranked = [x for x in (pick_product(products, state) or []) if x.get("affiliate_link") not in skipped]
    if not ranked:
        print("Nothing new to post. Add more products to the sheet (products whose photos show no person).")
        return
    if FORMAT_MODE == "reel":
        is_reel = True
    elif FORMAT_MODE == "image":
        is_reel = False
    else:
        is_reel = len(state["posts"]) % 2 == 0

    OUT_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(IST).strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory() as td:
        wd = Path(td)
        p = imgs = None
        for cand in ranked:
            print(f"Checking photos: {cand['product_name']}")
            try:
                imgs = get_images(cand, wd)
                p = cand
                break
            except NoCleanImages as e:
                print(f"  -> skipping {cand['product_name']}: {e}")
                if not DRY_RUN:
                    state.setdefault("skipped_people", []).append(cand.get("affiliate_link"))
        if not p:
            print("No product with person-free photos. Add products like kitchen, home, bags or jewellery photographed without models.")
            if not DRY_RUN:
                STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False))
            return
        print(f"Picked: {p['product_name']} ({p.get('commission_percent')}% commission) as {'REEL' if is_reel else 'IMAGE'}")

        out = OUT_DIR / (f"reel-{stamp}.mp4" if is_reel else f"post-{stamp}.jpg")
        if is_reel:
            {"warm": make_reel_warm, "full": make_reel_full}.get(REEL_STYLE, make_reel)(p, imgs, out, wd)
        else:
            make_image_post(p, imgs, out)
    caption = make_caption(p)
    out.with_suffix(".txt").write_text(caption, encoding="utf-8")
    print(f"Made {out.name}")

    if DRY_RUN:
        if is_reel:
            audio_id, label = find_music()
            print(f"Music check: {'would use ' + label if audio_id else label}")
        if PREVIEW_UPLOAD and env("FTP_HOST"):
            prev = out.with_name("preview-" + out.name)
            out.rename(prev)
            print(f"Preview (not posted): {upload(prev)}")
        print("DRY_RUN: not posting.\n--- caption ---\n" + caption)
        return
    url = upload(out)
    media_id, link = publish(url, caption, is_reel)
    print(f"Posted! {link}")
    state["posts"].append({"key": p["affiliate_link"], "name": p["product_name"],
                           "time": datetime.now(IST).isoformat(), "type": "reel" if is_reel else "image",
                           "media_id": media_id, "permalink": link,
                           "affiliate_link": p["affiliate_link"]})
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
