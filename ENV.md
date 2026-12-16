# Project .env

Access skills read identifiers from the project `.env`. The skill names the key. The project holds the value.

Walk up from the working directory to the first `.env`, and stop at the git root. A key already in the environment wins over the file. Do not print a value. If a required key is missing, stop and name the key.

A key whose name ends in `_JSON`, `_FILE`, or starts with `GMAIL_TOKEN_` is a path. The secret stays in that file.

When `.agents/access-notes/<skill-name>.md` exists in the project, read it after the skill. That file holds the project playbook. It is not a skill, and it is not this repository.

| Key | Skill |
| --- | --- |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | access-google |
| `GOOGLE_SERVICE_ACCOUNT_EMAIL` | access-google |
| `GOOGLE_CLOUD_PROJECT` | access-google |
| `GOOGLE_ACCESS_CHECK_SHEET_ID` | access-google |
| `GOOGLE_ACCESS_CHECK_DOC_ID` | access-google |
| `GA4_PROPERTY_*` | access-google-analytics |
| `GOOGLE_OAUTH_CLIENT_JSON` | access-gmail, access-google-analytics |
| `GOOGLE_OAUTH_LOGIN_HINT` | access-google-analytics |
| `GA4_USER_TOKEN_JSON` | access-google-analytics |
| `SPREADSHEET_ID` | access-google-sheets |
| `SHEET_RANGE` | access-google-sheets |
| `SHEET_GID` | access-google-sheets |
| `GVIZ_QUERY` | access-google-sheets |
| `GMAIL_TOKEN_*` | access-gmail |
| `CLOUDFLARE_ACCOUNT_ID` | access-cloudflare |
| `SLACK_BOT_TOKEN` | access-slack |
| `SLACK_WORKSPACE_URL` | access-slack |
| `SLACK_TEAM_ID` | access-slack |
| `SLACK_DM_USER_ID` | access-slack |
| `SLACK_CHANNEL_*` | access-slack |
| `FREESCOUT_BASE_URL` | access-scout |
| `FREESCOUT_API_KEY` | access-scout |
| `FREESCOUT_AGENT_USER_ID` | access-scout |
| `WIREGUARD_CONF_FILE` | access-wireguard |
| `WIREGUARD_NETNS` | access-wireguard |
