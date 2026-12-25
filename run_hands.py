"""Runs the normal auto-poster (autopost.py) with the "hands" reel style.
If the hands reel cannot be made for a product, the old warm wooden-wall reel is used instead."""
import requests
import autopost as a
import reel_hands

old_style = a.make_reel_warm


def make(p, imgs, out, workdir):
    try:
        return reel_hands.make(p, imgs, out, workdir, a.cutout, a.price_line(p)[0], a.DM_KEYWORD, a.pick_local_music(),
                               lambda u: requests.get(u, headers=a.UA, timeout=30).content)
    except Exception as e:
        print(f"Hands style failed ({e}); using the old style for this product.")
        return old_style(p, imgs, out, workdir)


a.make_reel_warm = make
a.REEL_STYLE = "warm"  # the slot replaced above

if __name__ == "__main__":
    a.main()
