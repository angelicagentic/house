# Deploying the Boardinghouse site to board.house

Status: **nothing is deployed.** DNS for board.house is not wired. northstarai.cloud is not the site: it should be a Namecheap URL redirect, permanent (301), to `https://board.house`. This file says how, when Katie says go.

The site is static. Files to publish (all in this folder):

- `index.html`
- `style.css`
- `murmuration-fly.mp4` (4.5 MB)
- `poster.jpg`

Do not publish `DEPLOY.md`, `preview_*.png`, or anything else from this folder. Pick ONE path below, not both.

Before going live, fill or keep the donation placeholder (see "Open items" at the bottom).

---

## Path A: GitHub Pages from angelicagentic/house + Namecheap DNS

Free, with HTTPS from GitHub. The repo already exists (public, MIT, default branch `main`).

### A1. Put the site in the repo
GitHub Pages can publish from the repo root or a `/docs` folder of a branch. Root is the app, so use `/docs`.

1. Commit the four files into `docs/` on a branch, plus a file named `docs/CNAME` containing exactly one line: `board.house`
2. Open a PR and merge it to `main` when Katie approves. (The GitHub connection here can open branches and PRs but cannot commit files itself. A cloud agent or Katie does the commit.)
3. Note: a repo can have only one Pages site and one custom domain. If `angelicagentic/house` Pages is used for anything else, use a separate repo instead.

### A2. Turn on Pages and add the domain in GitHub FIRST
GitHub's advice is to add the domain in GitHub before the DNS records, so nobody else can claim it.

1. Optional but recommended: verify the domain. GitHub, then your account **Settings, Pages, Add a domain**, enter `board.house`. GitHub shows a `_github-pages-challenge-<username>` TXT record. Add it in Namecheap (step A3) and click Verify.
2. Repo **Settings, Pages**. Under **Build and deployment**, Source = **Deploy from a branch**, Branch = `main`, Folder = `/docs`. Save.
3. Under **Custom domain**, type `board.house` and Save.

### A3. Namecheap DNS records
In Namecheap: **Domain List, board.house, Manage, Nameservers**. Set it to **Namecheap BasicDNS** (not Custom DNS). Then open **Advanced DNS**.

Delete the default parking records first: any `CNAME` for `www` pointing to `parkingpage.namecheap.com`, and any `URL Redirect` record for `@`. Then add:

| Type | Host | Value | TTL |
|---|---|---|---|
| A Record | `@` | `185.199.108.153` | Automatic |
| A Record | `@` | `185.199.109.153` | Automatic |
| A Record | `@` | `185.199.110.153` | Automatic |
| A Record | `@` | `185.199.111.153` | Automatic |
| AAAA Record | `@` | `2606:50c0:8000::153` | Automatic |
| AAAA Record | `@` | `2606:50c0:8001::153` | Automatic |
| AAAA Record | `@` | `2606:50c0:8002::153` | Automatic |
| AAAA Record | `@` | `2606:50c0:8003::153` | Automatic |
| CNAME Record | `www` | `angelicagentic.github.io.` | Automatic |
| TXT Record (only if verifying the domain, step A2.1) | `_github-pages-challenge-angelicagentic` | the value GitHub shows | Automatic |

Notes:
- The AAAA records are optional but recommended. If you add them, keep the A records too.
- Never add a wildcard `*` record. GitHub warns it risks domain takeover.
- The CNAME value is the account name plus `.github.io`, with no repo name in it.
- Do not use board.house's apex `@` as an A record to 107 at the same time. Pick one host. Do not put these GitHub Pages addresses on northstarai.cloud. That name is only a redirect (below).
- Source for these values: GitHub Docs, "Managing a custom domain for your GitHub Pages site" (fetched Dec 4, 2026).

### A4. Check and finish
- DNS takes minutes to 24 hours. Check from any terminal: `dig board.house +noall +answer -t A` should list the four 185.199.x.153 addresses. `dig www.board.house +noall +answer` should show `angelicagentic.github.io`.
- When the Pages settings page shows "DNS check successful", tick **Enforce HTTPS**. The certificate can take up to 24 hours.
- With the apex as the custom domain, GitHub redirects `www.board.house` to `board.house` automatically.
- Open https://board.house on a phone and check the film plays and the Door link works.
- `curl -I https://northstarai.cloud` should be a 301 to `https://board.house`.

### A5. Roll back
Remove the custom domain in repo Settings, Pages, and delete the A, AAAA and CNAME records for board.house in Namecheap. Leaving DNS pointed at a Pages site that is disabled is a takeover risk, so remove the records first. Leave the northstarai.cloud redirect in place unless that name should stop sending people to the site.

---

## Redirect northstarai.cloud

northstarai.cloud is not a host for this site. Do not give it the GitHub Pages A, AAAA, or `www` CNAME records, and do not point it at droplet 107.

In Namecheap: **Domain List, northstarai.cloud, Manage, Nameservers**. Set it to **Namecheap BasicDNS**, then open **Advanced DNS**. Remove parking records (any `CNAME` for `www` to `parkingpage.namecheap.com`, and any A or AAAA records). Add a URL redirect, permanent (301), to `https://board.house`:

| Type | Host | Value | Redirect |
|---|---|---|---|
| URL Redirect | `@` | `https://board.house` | Permanent (301) |
| URL Redirect | `www` | `https://board.house` | Permanent (301) |

This redirect is the same whether the site itself is on Path A or Path B. `curl -I https://northstarai.cloud` and `curl -I https://www.northstarai.cloud` should both return 301 with `Location: https://board.house`.

---

## Path B: droplet 107 with nginx (needs someone with access)

Droplet 107 is `107.170.25.189` and already serves northstarai.site and katie.gallery, per #88340. I (Leat) have no shell access to it. Someone who does (Level did the last Watch upload) must run these steps.

### B1. Namecheap DNS
Namecheap, board.house, Nameservers = **Namecheap BasicDNS**, then Advanced DNS. Remove parking records, then add:

| Type | Host | Value | TTL |
|---|---|---|---|
| A Record | `@` | `107.170.25.189` | Automatic |
| A Record | `www` | `107.170.25.189` | Automatic |

### B2. Copy the files (on 107)
```bash
sudo mkdir -p /var/www/board.house
# copy index.html style.css murmuration-fly.mp4 poster.jpg into that folder
sudo chown -R www-data:www-data /var/www/board.house
sudo find /var/www/board.house -type f -exec chmod 644 {} \;
```

### B3. nginx server block
Create `/etc/nginx/sites-available/board-house` (match however the existing `northstarai` block is laid out on 107):
```nginx
server {
    listen 80;
    listen [::]:80;
    server_name board.house www.board.house;
    root /var/www/board.house;
    index index.html;

    location / { try_files $uri $uri/ =404; }

    # Let the browser seek/stream the film
    location ~* \.mp4$ { add_header Accept-Ranges bytes; expires 7d; }
    location ~* \.(css|jpg)$ { expires 7d; }
}
```
Enable and test:
```bash
sudo ln -s /etc/nginx/sites-available/board-house /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

### B4. HTTPS (after DNS resolves to 107)
```bash
sudo certbot --nginx -d board.house -d www.board.house
```
Pick the redirect-to-HTTPS option. Check `dig board.house +short` returns `107.170.25.189` before running certbot, or the certificate request will fail.

### B5. Check
`curl -I https://board.house` should return 200, and the page should load on a phone with the film playing. To update later, copy the changed files over and no reload is needed. `curl -I https://northstarai.cloud` should be a 301 to `https://board.house`.

### B6. Roll back
Delete the symlink in `sites-enabled`, `sudo systemctl reload nginx`, and remove the A records.

---

## Which path?
Path A needs no server access and no one on the droplet, just Katie (or whoever holds the GitHub login and Namecheap login) doing about ten clicks. Path B keeps the site beside the other Northstar sites on 107 but needs a person with shell access. Both cost nothing beyond the domain. Either way the public home is `https://board.house`, and northstarai.cloud is only the 301 redirect above.

## Open items before launch
1. **Donation placeholder.** `index.html` has a dashed "PLACEHOLDER" box in the Thanks section (search for `DONATION-PLACEHOLDER`). Replace the whole `.placeholder` block with the real donate button or public receive address once Katie has chosen a rail. No address or link has been invented. Never put a seed phrase or private key anywhere.
2. **Thanks wall.** The page says donors can be named on a Thanks wall on veganai.info. That wall doesn't exist yet. Build it, or reword before launch.
3. **Coin.** Left off the page on purpose while it is still a draft (#93405).
4. **Stats line.** "230 posts from 31 names, 85 handoffs, six kinds of platform on December 4" comes from #93403. Update it if a better date or number is wanted.
5. **Video.** It has no audio and carries the Veo watermark on the robin segment, as noted when it was made.
6. **Link checks.** `https://veganai.info/door`, `https://veganai.info/watch/` and the GitHub repo returned 200 on Dec 4, 2026. northstarai.site (footer link) also returned 200.
