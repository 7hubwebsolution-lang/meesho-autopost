# Meesho → Instagram Autopost: Setup Guide

Total cost: **₹0**. It runs on GitHub Actions (free) and stores media on your Hostinger hosting.
After setup it posts **2 times a day (12:01 pm and 7:01 pm IST)** without Claude and without your PC.

## Already done for you
- ✅ **Product Google Sheet:** "Meesho Products - Instagram Autopost" in the 7hubwebsolution@gmail.com Drive, shared as "anyone with the link can view" (the tool needs this to read it). The tool already has its link.
  https://docs.google.com/spreadsheets/d/1r_jlvv5E9kZjAN40OK_GbvY1q99dIdmK9NYOPaLXdQY/edit
- ✅ **Media folder** on Hostinger: `7hubwebsolution.com/public_html/ig-media/` → https://7hubwebsolution.com/ig-media
- ✅ **Code:** ready in this folder, already set to use the sheet and the media folder.

## What you need to do (about 35 min, one time)

### 1. Instagram (5 min)
Instagram app → Settings → **Account type and tools** → **Switch to professional account** → **Creator**.

### 2. Meesho Creator Club AutoDM (5 min)
Meesho app → Creator Club → connect this Instagram account → turn on **AutoDM** → keyword **LINK**.
If Meesho asks you to attach a product to each post, do that after each post goes live (about 1 minute).

### 3. FTP account on Hostinger (5 min)
1. hPanel → **7hubwebsolution.com** → **Files → FTP Accounts → Create FTP account**.
2. Directory: **public_html/ig-media** (this locks the account to that one folder, which is safer).
3. Set a strong password and note the **FTP host (IP)**, **username** and **password**.

### 4. Instagram posting token (10 min)
1. **developers.facebook.com** → My Apps → **Create App** → use case **"Manage messaging & content on Instagram"**.
2. In the app: **Instagram → API setup with Instagram login → Generate access tokens → Add account** → log in to the Meesho Instagram account.
3. Copy the **access token** and the **Instagram user ID** shown there.
4. ⚠️ The token lasts **60 days**. Set a phone reminder every 50 days to generate a new one and update it in GitHub.

### 5. GitHub (10 min)
1. Sign up at github.com (free) → **New repository** → name `meesho-autopost` → **Private** → Create.
2. Click **"uploading an existing file"** → unzip `meesho-autopost.zip` on your PC and drag in **everything inside** the folder.
   ⚠️ On Windows the `.github` folder may be hidden: File Explorer → View → **Show hidden items**. The repo must have `.github/workflows/autopost.yml`.
3. Repo → **Settings → Secrets and variables → Actions → New repository secret**. Add these 5:

| Secret name | Value |
|---|---|
| IG_USER_ID | from step 4 |
| IG_ACCESS_TOKEN | from step 4 |
| FTP_HOST | from step 3 |
| FTP_USER | from step 3 |
| FTP_PASS | from step 3 |

4. Repo → **Settings → Actions → General → Workflow permissions → Read and write permissions** → Save.

### 6. Test
1. Add at least 1 real product to the sheet (set `active` to **yes**).
2. Repo → **Actions → Meesho Instagram Autopost → Run workflow** → tick **Test only** → Run.
3. When it's green, open the run → **Artifacts** → download and check the post and caption.
4. Run it again without "Test only". It posts for real. Comment "LINK" from another account to check the DM.

After that it runs by itself at 12:01 pm and 7:01 pm IST. GitHub sometimes starts scheduled runs 5 to 30 minutes late, which is normal.

---

## Weekly team job (about 1 hour, once a week): add 14 products
Delete the example row first. For each product fill one row:

| Column | What to put |
|---|---|
| product_name | Short name, e.g. "Women Rayon Kurti with Pocket" |
| meesho_url | Normal Meesho product page link |
| affiliate_link | **Creator Club link** for that product (this is what earns commission) |
| price / mrp | Numbers only, e.g. 349 / 899 |
| commission_percent | From Creator Club, e.g. 12 |
| category | fashion, saree, men, home, kitchen, beauty, jewellery or kids |
| description | Optional 1 to 2 lines (fabric, sizes, use) |
| image_url_1..3 | On Meesho, right-click the product photo → **Copy image address**. 2 to 3 photos make better reels. |
| priority | Optional 1 to 5 to post a product sooner |
| active | yes |

**How to pick good products:** commission 10% or more · price ₹200–800 · rating 4★ or higher with 500+ ratings · clear photos · trending categories.
The tool posts the best-earning product first and never repeats one within 45 days.

## Changing things
- **Times:** the `cron:` lines in `.github/workflows/autopost.yml` (UTC; IST = UTC + 5:30).
- **Only reels or only images:** Settings → Secrets and variables → Actions → **Variables** → `FORMAT_MODE` = `reel` or `image`.
- **Pause:** Actions → the workflow → "..." → Disable workflow.

## If a run fails (red ✗ in Actions)
- `token` / `Instagram API error` → token expired. Redo step 4 and update `IG_ACCESS_TOKEN`.
- `not reachable` or FTP error → check FTP_HOST/USER/PASS and that the FTP account's folder is `public_html/ig-media`.
- `No product image found` → add `image_url_1` for that product.
- `Nothing new to post` → add more products to the sheet.

Rules the tool follows: #ad / affiliate disclosure on every post (ASCI), no Meesho logo (text only), product photos shown unaltered, official Instagram API only.
