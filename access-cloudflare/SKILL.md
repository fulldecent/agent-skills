---
name: access-cloudflare
description: >
  Operate Cloudflare with Wrangler CLI and API tokens. Never drive
  dash.cloudflare.com in the agent browser. Use for Wrangler, Pages, zone DNS,
  CLOUDFLARE_ACCOUNT_ID, or /access-cloudflare.
---

# Cloudflare access

Keys are in [ENV.md](../ENV.md). Load `CLOUDFLARE_ACCOUNT_ID` from the project `.env`.

Use Wrangler (`npx wrangler`) and the HTTP API with a token. Do not open `dash.cloudflare.com` in the agent browser. Login pages bot-check; OAuth in that profile does not stick. The human uses their own browser only to mint a token or add a zone when the CLI cannot.

Credentials after `npx wrangler login` live in `~/.wrangler/config/default.toml`. Do not print the token.

Project hostnames, Pages project names, and the zone's assigned nameservers are in `.agents/access-notes/access-cloudflare.md` when that file exists.

## What OAuth can and cannot do

`npx wrangler whoami` OAuth is enough for Pages project create and deploy. Scopes include zone (read) and pages (write). They do not include zone create or DNS record write. `POST /zones` and `/dns_records` return 403. OAuth also cannot create an API token. `POST /user/tokens` returns 403.

Zone create: the human adds the site in their dashboard, then pastes the two `*.ns.cloudflare.com` names Cloudflare shows for that zone.

DNS write: a short-lived Account API token with DNS Write on the zones. A Pages deploy token can list zones and still 403 on `/dns_records`. Wrangler OAuth has no DNS-write scope. The human mints the token in their browser, writes it to a mode-600 file outside the repo, and the agent uses it and then deletes the file. Do not put that token in git or in GitHub secrets. Do not open `dash.cloudflare.com` in the agent browser.

Pages custom domains via API: `POST /accounts/{CLOUDFLARE_ACCOUNT_ID}/pages/projects/{name}/domains`. Apex hosting requires this account to own the zone (CNAME flattening). For an apex-canonical site, do not move the canonical host to `www`. Hostname status stays `CNAME record not set` until `@` CNAMEs to `{project}.pages.dev`, so that status cannot be the gate.

## Pages preview names

The Pages project name is the `pages.dev` identifier. These two sites use these names:

- `phor.net` uses project `phor-net`, which is `https://phor-net.pages.dev`
- `blog.phor.net` uses project `blog-phor-net`, which is `https://blog-phor-net.pages.dev`

For another hostname, replace each dot with a hyphen, then run `npx wrangler pages project list` and confirm that name is unused. `foo-bar.example.com` and `foo.bar-example.com` both become `foo-bar-example-com`.

Claim the identifier locally with the CLI before the first deploy. Do not create the project from GitHub Actions. Do not connect the project to Git. A direct-upload project cannot attach Git later.

```sh
npx wrangler pages project create phor-net --production-branch main
npx wrangler pages project list
```

The list must show the project and its `pages.dev` hostname. A later upload uses `npx wrangler pages deploy`. GitHub Actions may run that deploy with repository secrets `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`. The human mints the Pages token in their own browser, because the CLI cannot create it. Do not add a repository script that refreshes a Cloudflare login.

## Flip to Pages

Send the proxied apex CNAME only after the certificate pack is active. A minute of HTTP 522 while the hostname still says pending is normal. The done check is the live HTTPS `<title>`. If 522 continues, put the DNS-only origin address back. A DNS-only CNAME to `{project}.pages.dev` does not restore the browser. Do not revert the nameservers.

## www to apex

Dashboard card Redirect from WWW to root. The request stays `https://www.*`. The target stays `https://${1}`. Status 301. Check Preserve query string. While `www` is DNS-only, "This rule may not apply" is a false alarm: Ignore and deploy. Do not choose Create a new proxied DNS record.
