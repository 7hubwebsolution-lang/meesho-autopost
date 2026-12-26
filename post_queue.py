"""Posts the next finished reel from the "queue" branch (folder queue/reels). One reel per run.

Each reel is two files with the same name: 01-code.mp4 and 01-code.json
json: {"product_name", "affiliate_link", "price", "description"}
Nothing is posted when the queue is empty. No other reel style is ever posted.
"""
import json, os
from datetime import datetime, timedelta
from pathlib import Path

import autopost as a
import run_hands as rh

Q = Path(os.environ.get("QUEUE_DIR", "queue")) / "reels"
TAGS = ("#meeshofinds #meesho #coordset #coordsetforwomen #koreanfashion #outfitideas "
        "#trendyoutfits #girlsfashion #budgetfashion #meeshohaul")


def caption(p):
    lines = [f"#ad | {p['product_name']} - available on Meesho", "", p.get("description", ""), "",
             f"Price: ₹{int(a.num(str(p['price'])))}", "",
             f'Comment "{a.DM_KEYWORD}" and I\'ll send you the link in DM', "",
             "Video made with AI from the product photo. Colour and fit can differ a little.",
             "Price can change on Meesho. Check before you buy.",
             "Affiliate link: I may earn a commission if you buy, at no extra cost to you.", "", TAGS]
    return "\n".join(lines)[:2150]


def main():
    now, state = datetime.now(a.IST), a.load_state()
    last = {}
    for x in state["posts"]:
        last[x["key"]] = datetime.fromisoformat(x["time"])
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and last:
        gap = (now - max(last.values())).total_seconds() / 3600
        if gap < a.MIN_GAP_HOURS:
            return print(f"Last post was {gap:.1f} h ago. Skipping this slot.")
    videos = sorted(Q.glob("*.mp4"))
    print(f"{len(videos)} reel(s) in the queue")
    for v in videos:
        meta = v.with_suffix(".json")
        if not meta.exists():
            print(f"{v.name}: details file missing, skipped")
            continue
        p = json.loads(meta.read_text(encoding="utf-8"))
        key = p["affiliate_link"]
        if key in last and now - last[key] < timedelta(days=a.REPOST_AFTER_DAYS):
            print(f"{p['product_name']}: already posted, removed from the queue")
            if not a.DRY_RUN:
                v.unlink(); meta.unlink()
            continue
        text = caption(p)
        print(f"Next: {p['product_name']}\n--- caption ---\n{text}\n---")
        if a.DRY_RUN:
            return print(rh.upload(v))
        media_id, link = rh.publish(str(v), text, True)
        print(f"Posted! {link}")
        state["posts"].append({"key": key, "name": p["product_name"], "time": datetime.now(a.IST).isoformat(), "type": "reel",
                               "media_id": media_id, "permalink": link, "affiliate_link": key})
        a.STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False))
        v.unlink(); meta.unlink()
        return
    print("Nothing to post. Add finished reels to the queue branch.")


if __name__ == "__main__":
    main()
