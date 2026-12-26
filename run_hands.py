"""Runs the normal auto-poster (autopost.py) with the "hands" reel style.
If the hands reel cannot be made for a product, the old warm wooden-wall reel is used instead.

Reels are sent straight to Instagram with Meta's official resumable upload
(developers.facebook.com > Instagram Platform > Resumable Uploads), so no FTP hosting or password is needed.
"""
import time
from pathlib import Path

import requests
import autopost as a
import reel_hands

old_style, old_upload, old_publish = a.make_reel_warm, a.upload, a.publish


def make(p, imgs, out, workdir):
    try:
        return reel_hands.make(p, imgs, out, workdir, a.cutout, a.price_line(p)[0], a.DM_KEYWORD, a.pick_local_music(),
                               lambda u: requests.get(u, headers=a.UA, timeout=30).content)
    except Exception as e:
        print(f"Hands style failed ({e}); using the old style for this product.")
        return old_style(p, imgs, out, workdir)


def send_reel(path, caption):
    """Create an Instagram reel container and send the file to it. Nothing is published here. Returns the container id."""
    ig = a.env("IG_USER_ID", required=True)
    cid = a.graph("POST", f"{ig}/media", media_type="REELS", upload_type="resumable", caption=caption, share_to_feed="true")["id"]
    data = Path(path).read_bytes()
    r = requests.post(f"https://rupload.facebook.com/ig-api-upload/{a.GRAPH_VERSION}/{cid}", data=data, timeout=300,
                      headers={"Authorization": "OAuth " + a.env("IG_ACCESS_TOKEN", required=True), "offset": "0", "file_size": str(len(data))})
    try:
        ok = r.json().get("success")
    except ValueError:
        ok = False
    if not ok:
        raise RuntimeError(f"Instagram did not accept the video file (HTTP {r.status_code}): {r.text[:300]}")
    print(f"Video sent directly to Instagram ({len(data) / 1e6:.1f} MB), no FTP used")
    return cid


def upload(path):
    if Path(path).suffix != ".mp4":
        return old_upload(path)
    if not a.DRY_RUN:
        return str(path)  # publish() below sends the file itself
    cid = send_reel(path, "test")  # test run: check that Instagram accepts it; the container is never published
    for _ in range(30):
        st = a.graph("GET", cid, fields="status_code").get("status_code")
        if st != "IN_PROGRESS":
            break
        time.sleep(5)
    if st != "FINISHED":
        raise RuntimeError(f"Instagram could not process the test video ({st})")
    return "Instagram accepted the test video. Watch it under Actions > this run > Artifacts"


def publish(media, caption, is_reel):
    if not is_reel or str(media).startswith("http"):
        return old_publish(media, caption, is_reel)
    return a.finish_publish(a.env("IG_USER_ID", required=True), send_reel(media, caption), None)


a.make_reel_warm, a.upload, a.publish = make, upload, publish
a.REEL_STYLE = "warm"  # the slot replaced above

if __name__ == "__main__":
    a.main()
