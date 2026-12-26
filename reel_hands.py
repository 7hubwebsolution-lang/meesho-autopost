"""Reel style "hands": hands hold the REAL product photos in a cosy lamp-lit room.
The background and hands are fixed pictures (assets/room); the product always comes from the sheet's photos.
Optional sheet columns girl_image_1 / girl_image_2: extra pictures shown at the end of the reel."""
import io, math, random, subprocess
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

A = Path(__file__).resolve().parent / "assets" / "room"
W, H, FPS = 1080, 1920, 30
K = 1296 / 1449            # plate pixels per layout unit
PW, PH = 1296, 2304


def _im(name, flag=1):
    im = cv2.imread(str(A / name), flag)
    if im is None:
        raise RuntimeError(f"Missing file assets/room/{name}")
    return im


def _mix(dst, src, mask):
    a = mask.astype(np.float32)[..., None] / 255
    return (dst * (1 - a) + src * a).astype(np.uint8)


def _place(plate, rgba, x, y, shadow=True):
    h, w = rgba.shape[:2]
    lay, m = np.zeros((PH, PW, 3), np.uint8), np.zeros((PH, PW), np.uint8)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(PW, x + w), min(PH, y + h)
    lay[y0:y1, x0:x1] = rgba[y0 - y:y1 - y, x0 - x:x1 - x, :3]
    m[y0:y1, x0:x1] = rgba[y0 - y:y1 - y, x0 - x:x1 - x, 3]
    if shadow:
        s = cv2.GaussianBlur(cv2.warpAffine(m, np.float32([[1, 0, 22], [0, 1, 30]]), (PW, PH)), (0, 0), 20)
        plate = (plate * (1 - s.astype(np.float32)[..., None] / 255 * .55)).astype(np.uint8)
    return _mix(plate, lay, m)


def _bgra(im):
    return cv2.cvtColor(np.asarray(im.convert("RGBA")), cv2.COLOR_RGBA2BGRA)


def _hang(cut):
    """Scale the cut-out so both hands really hold its top edge. None if its shape does not allow that."""
    a = np.asarray(cut.getchannel("A")) > 128
    h, w = a.shape
    xs = np.where(a[int(h * .05)])[0]
    if len(xs) < w * .2:
        return None
    grip = max(4, int((xs[-1] - xs[0]) * .10))  # solid cloth needed under both hands
    row = a[int(h * .05)]
    if row[xs[0]:xs[0] + grip].mean() < .95 or row[xs[-1] - grip:xs[-1] + 1].mean() < .95:
        return None
    s = 735 * K / (xs[-1] - xs[0])
    if not (850 * K < h * s < 1800 * K and w * s < 1400 * K):
        return None
    return cut.resize((int(w * s), int(h * s)), Image.LANCZOS), int(731 * K - (xs[0] + xs[-1]) / 2 * s)


def _hold(photo, cut):
    plate = _im("hold_bg.jpg")
    front = plate.copy()
    hang = None  # this room needs the full photo behind the hands
    if hang:
        im, x = hang
        plate = _place(plate, _bgra(im), x, int(540 * K))
    else:  # the photo itself, as a print held by the hands
        b = 16
        s = min(990 * K / photo.width, 1330 * K / photo.height)
        ph = photo.resize((int(photo.width * s), int(photo.height * s)), Image.LANCZOS)
        im = Image.new("RGB", (ph.width + 2 * b, ph.height + 2 * b), (252, 249, 243))
        im.paste(ph, (b, b))
        if im.width < 900 * K:
            c = Image.new("RGB", (int(940 * K), im.height), (252, 249, 243)); c.paste(im, ((c.width - im.width) // 2, 0)); im = c
        plate = _place(plate, _bgra(im), int(730 * K - im.width / 2), int(728 * K))
    return _mix(plate, front, _im("hold_mask.png", 0))


def _body(cut, w, h):
    """The garment's body only, in the packet's shape, so cloth fills it. None if the shape does not allow that."""
    if cut is None:
        return None
    al = np.asarray(cut.getchannel("A")) > 128
    H0, W0 = al.shape
    cols = np.where(al[int(H0 * .10):int(H0 * .75)].mean(0) > .9)[0]
    if len(cols) < .3 * W0:
        return None
    x0, x1 = int(cols[0]), int(cols[-1])
    bh = int((x1 - x0) * h / w)
    for y0 in range(int(H0 * .015), int(H0 * .30), max(1, H0 // 60)):
        if y0 + bh <= H0 and al[y0:y0 + bh, x0:x1].mean() > .95:
            im = cut.crop((x0, y0, x1, y0 + bh))
            px = np.asarray(im)
            base = Image.new("RGB", im.size, tuple(int(v) for v in np.median(px[px[..., 3] > 200][:, :3], 0)))
            base.paste(im, (0, 0), im)
            return base
    return None


def _packet(photo, cut):
    plate = _im("pack.jpg")
    front = plate.copy()
    w, h = int(764 * K), int(780 * K)
    base = _body(cut, w, h)
    if base is None:  # tilted or folded product: zoom into the middle of the real photo instead
        r = min(photo.width / w, photo.height / h) * .74
        cx, cy = photo.width / 2, photo.height / 2
        base = photo.crop((int(cx - w * r / 2), int(cy - h * r / 2), int(cx + w * r / 2), int(cy + h * r / 2)))
    s = max(w / base.width, h / base.height)
    im = base.resize((max(w, round(base.width * s)), max(h, round(base.height * s))), Image.LANCZOS)
    x0, y0 = (im.width - w) // 2, (im.height - h) // 5; im = im.crop((x0, y0, x0 + w, y0 + h))
    m = Image.new("L", (w, h), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), 22, fill=255); im.putalpha(m)
    quad = np.float32([(252, 1024), (996, 848), (1178, 1640), (447, 1838)]) * K  # inside of the tilted packet
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (w, 0), (w, h), (0, h)]), quad)
    plate = _place(plate, cv2.warpPerspective(_bgra(im), M, (PW, PH), flags=cv2.INTER_LINEAR), 0, 0, shadow=False)
    src = np.float32([(338, 800), (1114, 800), (1114, 1816), (338, 1816)]) * K
    g = cv2.warpPerspective(_im("gloss.jpg", 0), cv2.getPerspectiveTransform(src, quad), (PW, PH))
    plate = cv2.add(plate, cv2.merge([cv2.convertScaleAbs(g, alpha=.75)] * 3))
    return _mix(plate, front, _im("pack_mask.png", 0))


def _full(photo):
    """Photo fills the screen width on a blurred copy of itself."""
    im = cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR)
    h, w = im.shape[:2]
    s = max(PW / w, PH / h); bg = cv2.resize(im, (int(w * s) + 1, int(h * s) + 1))
    y, x = (bg.shape[0] - PH) // 2, (bg.shape[1] - PW) // 2
    bg = bg[y:y + PH, x:x + PW]
    if h / w > 1.65:
        return bg.copy()
    bg = cv2.convertScaleAbs(cv2.resize(cv2.GaussianBlur(cv2.resize(bg, (PW // 8, PH // 8)), (0, 0), 9), (PW, PH)), alpha=.6)
    s = PW / w; fg = cv2.resize(im, (PW, int(h * s)), interpolation=cv2.INTER_CUBIC)
    y = (PH - fg.shape[0]) // 2; bg[y:y + fg.shape[0]] = fg
    return bg


def _font(size):
    return ImageFont.truetype(str(A / "Poppins-Bold.ttf"), size)


def _fit(d, text, size, maxw=940):
    while size > 34 and d.textlength(text, font=_font(size)) > maxw:
        size -= 2
    return _font(size)


def _layer(draw_fn):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); draw_fn(ImageDraw.Draw(im))
    a = _bgra(im).astype(np.float32); a[..., :3] *= a[..., 3:] / 255
    return a.astype(np.uint8)


def _over(dst, lay, s=1.0, piv=(540, 960)):
    if s != 1:
        lay = cv2.warpAffine(lay, cv2.getRotationMatrix2D(piv, 0, s), (W, H))
    ia = 255 - lay[..., 3]
    return cv2.add(cv2.multiply(dst, cv2.merge([ia] * 3), scale=1 / 255), lay[..., :3])


def _pop(t):
    t = max(0.0, min(1.0, t / .35)); return max(.02, 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2)


def _cam(im, z, ang=0, dx=0, dy=0):
    M = cv2.getRotationMatrix2D((PW / 2, PH / 2), ang, z * W / PW); M[:, 2] += (W / 2 - PW / 2 + dx, H / 2 - PH / 2 + dy)
    return cv2.warpAffine(im, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def make(p, imgs, out, workdir, cutout, price, keyword, track, fetch):
    photos = [Image.open(i).convert("RGB") for i in imgs[:3]]
    cuts = []
    for i in imgs[:3]:
        try:
            cuts.append(cutout(i))
        except Exception as e:
            print(f"  cut-out not available ({e}); using the photo"); cuts.append(None)
    n = len(photos)
    # packet: the photo that shows the garment upright (embroidery / neckline visible), else the first one
    k = next((i for i in range(n) if _body(cuts[i], 776, 990) is not None), 0)
    scenes = [("pack", _packet(photos[k], cuts[k]), 3.1)]
    scenes += [("hold", _hold(photos[i % n], cuts[i % n]), 2.3) for i in range(max(1, min(n, 2)))]
    girls = []
    for c in ("girl_image_1", "girl_image_2"):
        if p.get(c):
            try:
                girls.append(_full(Image.open(io.BytesIO(fetch(p[c]))).convert("RGB")))
            except Exception as e:
                print(f"  could not load {c}: {e}")
    if girls:
        scenes += [("full", g, 2.6) for g in girls]
    else:
        scenes += [("full", _full(photos[-1]), 2.2), ("hold", _hold(photos[0], cuts[0]), 2.7)]
    name = p["product_name"]

    def title(d):
        for t, y, s, c in (("Available on Meesho", 235, 88, "white"), (name, 345, 76, (255, 225, 60))):
            d.text((540, y), t, font=_fit(d, t, s), fill=c, anchor="mm", stroke_width=7, stroke_fill=(62, 36, 22))
    def end(d):
        if price:
            d.rounded_rectangle((270, 1350, 810, 1485), 67, fill=(255, 217, 51)); d.text((540, 1418), f"Only {price}", font=_font(80), fill=(64, 8, 26), anchor="mm")
        d.rounded_rectangle((170, 1510, 910, 1645), 67, fill=(97, 10, 41)); t = f'Comment "{keyword}"'
        d.text((540, 1578), t, font=_fit(d, t, 74, 640), fill="white", anchor="mm")
    T, E, AD = _layer(title), _layer(end), _layer(lambda d: d.text((1040, 60), "#ad", font=_font(32), fill="white", anchor="ra", stroke_width=2, stroke_fill="black"))

    raw = Path(workdir) / "hands_video.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(raw)], stdin=subprocess.PIPE)
    count = 0
    for si, (kind, im, sec) in enumerate(scenes):
        N = round(sec * FPS)
        for f in range(N):
            u = f / FPS; x = f / N; q = (1 - min(1, u / .3)) ** 3
            if kind == "pack":
                d = _cam(im, 1.06 + .10 * x + .25 * q, 1.3 * math.sin(u * 2.1), 6 * math.sin(u * 1.7), 10 * math.sin(u * 2.6))
            elif kind == "hold":
                d = _cam(im, 1.05 + .06 * x + .12 * q, math.sin(u * 2.6), 0, 30 * q + 8 * math.sin(u * 2.4))
            else:
                d = _cam(im, 1.02 + .12 * x, 0, 0, 30 * x)
            if si == 0 and u > .25: d = _over(d, T, _pop(u - .25), (540, 290))
            if si == len(scenes) - 1 and u > .35: d = _over(d, E, _pop(u - .35), (540, 1500))
            d = _over(d, AD)
            if si and u < .1: d = cv2.addWeighted(d, .5 + 5 * u, np.full_like(d, 255), .5 - 5 * u, 0)
            enc.stdin.write(cv2.cvtColor(d, cv2.COLOR_BGR2RGB).tobytes()); count += 1
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError("ffmpeg failed while making the hands reel")
    dur = count / FPS
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw)]
    if track:
        print(f"Music: {track.name}")
        cmd += ["-stream_loop", "-1", "-ss", str(random.choice([0, 4, 8])), "-i", str(track)]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    cmd += ["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", f"volume=0.8,afade=t=in:d=0.3,afade=t=out:st={dur - 1.2:.2f}:d=1.2",
            "-c:a", "aac", "-b:a", "128k", "-t", f"{dur:.2f}", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out
