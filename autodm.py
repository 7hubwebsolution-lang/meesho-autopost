"""
Auto-DM: every run, look at recent reels/posts made by autopost.py.
When someone comments the keyword (default LINK), send them the product's
affiliate link in a private DM (Instagram "private reply"), once per comment,
and reply "Sent you a DM" under their comment.

Needs secret IG_DM_TOKEN = Page access token of the Facebook Page linked to the
Instagram account, with instagram_manage_comments + instagram_manage_messages.
"""
import json, os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent
POSTED = ROOT / "posted.json"
SENT = ROOT / "dm_sent.json"
HOST = os.environ.get("GRAPH_HOST", "https://graph.facebook.com")
VER = os.environ.get("GRAPH_VERSION", "v25.0")
TOKEN = os.environ.get("IG_DM_TOKEN") or os.environ.get("IG_MUSIC_TOKEN")
IG_USER_ID = os.environ.get("IG_USER_ID", "17841412828626617")
KEYWORD = os.environ.get("DM_KEYWORD", "LINK").strip().lower()
OWN_USERNAME = os.environ.get("IG_USERNAME", "kd.trendybasket").lower()
PUBLIC_REPLY = os.environ.get("DM_PUBLIC_REPLY", "1") == "1"
DAYS = 7  # Instagram allows a private reply only within 7 days of the comment
MSG = os.environ.get("DM_MESSAGE",
    "Hi! 😊 Here is the link for {name}:\n{link}\n\n"
    "Price can change on Meesho, please check before ordering. "
    "(Affiliate link: I may earn a small commission.)")

def graph(method, path, **params):
    params["access_token"] = TOKEN
    r = requests.request(method, f"{HOST}/{VER}/{path}",
                         **({"params": params} if method == "GET" else {"data": params}), timeout=60)
    j = r.json()
    if "error" in j:
        raise RuntimeError(j["error"].get("message", str(j["error"])))
    return j

def load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default

def main():
    if not TOKEN:
        sys.exit("Missing IG_DM_TOKEN / IG_MUSIC_TOKEN secret.")
    posts = load(POSTED, {"posts": []}).get("posts", [])
    sent = load(SENT, {"comments": []})
    done = set(sent["comments"])
    cutoff = datetime.now(timezone.utc) - timedelta(days=DAYS)
    recent = [p for p in posts if p.get("media_id") and
              datetime.fromisoformat(p["time"]).astimezone(timezone.utc) > cutoff]
    print(f"Checking {len(recent)} post(s) from the last {DAYS} days")
    count = 0
    for p in recent:
        link = p.get("affiliate_link")
        if not link:
            continue
        try:
            comments = graph("GET", f"{p['media_id']}/comments",
                             fields="id,text,username,timestamp", limit=100).get("data", [])
        except Exception as e:
            print(f"  could not read comments on {p['name']}: {e}")
            continue
        for c in comments:
            if c["id"] in done or (c.get("username") or "").lower() == OWN_USERNAME:
                continue
            if KEYWORD not in (c.get("text") or "").lower():
                continue
            try:
                graph("POST", f"{IG_USER_ID}/messages",
                      recipient=json.dumps({"comment_id": c["id"]}),
                      message=json.dumps({"text": MSG.format(name=p["name"], link=link)}))
                print(f"  DM sent to @{c.get('username')} for {p['name']}")
                count += 1
                if PUBLIC_REPLY:
                    try:
                        graph("POST", f"{c['id']}/replies", message=f"Thank you @{c.get('username')}! 💜 Sent you the link in DM 📩")
                    except Exception as e:
                        print(f"    (public reply failed: {e})")
            except Exception as e:
                print(f"  DM to @{c.get('username')} failed: {e}")
                if "7 days" not in str(e) and "already" not in str(e).lower():
                    continue  # try again next run
            done.add(c["id"])
    sent["comments"] = sorted(done)[-5000:]
    SENT.write_text(json.dumps(sent, indent=1))
    print(f"Done. {count} DM(s) sent.")

if __name__ == "__main__":
    main()
