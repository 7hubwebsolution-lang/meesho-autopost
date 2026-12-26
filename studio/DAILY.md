# Daily job: keep 5 finished reels ready for @kd.trendybasket

GitHub Actions posts one reel from the `queue` branch at about 10:01, 13:01, 16:01, 19:01 and 21:31 IST.
The daily job only has to refill the queue. Target: at least 5 reels waiting (10 is the maximum).

## Product rules (owner's choice)
- Only trendy girls' western sets: top + pant / co-ord / cargo / jogger sets. No kurti, saree, dress material, kids, home, beauty.
- Rating 4.0 or more, in stock, roughly ₹300-700, and a clear photo that shows the whole outfit.
- Never repeat a product that is in posted.json from the last 45 days or already in the queue.

## Steps for each reel
1. Clone the repo (read only from the sandbox). Read posted.json and the `queue` branch, and the Google Sheet
   "Meesho Products - Instagram Autopost" (id 1r_jlvv5E9kZjAN40OK_GbvY1q99dIdmK9NYOPaLXdQY). Take the next unposted trendy set.
2. In Chrome open the Meesho link. Check price, stock and rating today. Use today's price; correct the sheet if it changed.
3. Open the product image (images.meesho.com/..._512.jpg) in Chrome, take a screenshot, and crop the photo from the saved screenshot.
   Prefer a clothes-only photo.
4. Google Vids (docs.google.com/videos, account 7hubwebsolution@gmail.com) > Create AI videos.
   Settings: Omni, 720p, Portrait, x1, 10s. Ingredients in this order: product photo, studio/style-packet.jpg, studio/style-girl.jpg.
   Click into the prompt box before typing. Never buy credits or upgrade a plan. If the free seconds are finished, stop and report.
5. Prompt (fill in OUTFIT with an exact description of the product photo: colours, sleeves, collar, zip, prints, stripes, pant shape):
   "Vertical 9:16 realistic phone video, 10 seconds. Image1 is the PRODUCT: a top and pants set. Image2 and Image3 are only for STYLE
   (rooms, hands, girl, light); do not use the black shirt, lavender pants or bows from them. Use the exact outfit from Image1: OUTFIT.
   Do not change or add anything. 0-2 sec: two hands in black sweater sleeves hold the folded outfit in a clear plastic packet, in the
   cosy room of Image2, turning it gently. 2-4 sec: the hands hold up only the top by its shoulders, gently swaying. 4-6 sec: the hands
   hold up only the pants by the waistband, gently swaying, then a bright white flash. 6-10 sec: the room of Image3 with white curtain,
   palm plant and lamp. The adult woman wears the full outfit with white sneakers and takes a mirror selfie, phone covering her face,
   turning slightly to the side and back to the front. No text, no logo, no music, no talking."
6. Set the page size to Portrait 9:16, Insert the clip, File > Export to Drive, then download the mp4 with the Drive connector.
7. LOOK at frames from every scene next to the product photo. Colours, sleeves, collar, zip, prints, stripes and pant shape must match,
   hands and body must look natural. If something is wrong, try once more; if still wrong, skip the product.
8. python3 studio/finish.py video.mp4 "Short Title" PRICE NN-code.mp4   (NN = next number so the order is kept, code = Meesho code)
   Look at the result once: text must not cover her face.
9. Write NN-code.json: {"product_name","affiliate_link","price","description"}. Description must be true (from the Meesho page).
10. In Chrome open github.com/7hubwebsolution-lang/meesho-autopost/upload/queue/reels , add the mp4 and the json, commit directly to `queue`.

## Also
- Check that yesterday's slots really posted (posted.json). If a run failed, read its log and report the reason simply.
- When fewer than 10 unposted sets are left in the sheet, find new ones on Meesho and add rows (active = yes).
- Do not touch passwords, tokens, the photos_checked column, or Meesho's affiliate website. A CAPTCHA or sign-in page: stop and report.
- Tell the owner which products are queued, so each can be linked in Meesho AutoDM.
