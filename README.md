# Xora Helper | Command Center

Independent Discord bot and dashboard for Xora Esports. Based on the EDR Bot design, with the supplied Xora logo and banner, red-and-graphite dashboard, branded webhooks, and its own SQLite database. Deploy as a **new service**; do not overwrite another bot's repository, tokens or volume.

## Features
- Four preset ticket types: staff (four sections), Fortnite, support and business. Editable questions, dropdowns or typed responses, categories and roles. Create custom ticket types directly in the dashboard; disable or re-enable workflows without losing their history. Claim, unclaim, escalation, two-step close, transcripts and stats.
- Security rules, log-only mode by default, configurable punishments, moderation logs, message edits/deletes (known content cached for seven days), role updater logs and independent audit destinations.
- One-click role verification or optional image CAPTCHA; choose non-privileged role.
- Moderation cases, server lock/unlock, chess, 8-ball, command help, warnings and welcome messages.
- Announcement webhooks with Xora Helper's name and logo. Interactive ticket/verification buttons use the bot identity because incoming webhooks cannot process bot callbacks.
- Optional social tab retained; empty by default. You can use NotifyMe instead without any social API credentials.
- Website, roster requirements, guidelines, color and custom emoji IDs configurable under Announcements. The player requirements are a generic starter template, not official Xora policy. No other organization’s IDs, website or player thresholds are inherited.

## 1. Discord application
1. Open https://discord.com/developers/applications and create a new application named **Xora Helper**.
2. Under Bot, upload `static/logo.png` as the avatar. Set the banner in your bot profile if supported. Enable **Server Members Intent** and **Message Content Intent**. Reset and privately copy the bot token.
3. Install the application into your Xora server with bot and applications.commands scopes. Grant permissions for features you use: View Audit Log, Manage Channels, Manage Roles, Manage Messages, Manage Webhooks, Moderate Members, Kick Members, Ban Members, Send Messages, Embed Links, Attach Files, Read Message History, View Channels and Use External Emojis if needed. Place the bot role above roles it manages. Test security in log-only mode before enabling live actions. Never give verification or staff roles inappropriate permissions.
4. In Discord, enable Developer Mode (Settings > Advanced), right-click the server and Copy Server ID.

## 2. GitHub and Railway
1. Extract the entire ZIP. Create a new **private** GitHub repository, e.g. xora-assistant. Upload all extracted files directly to repository root including Dockerfile, requirements.txt, railway.json, main.py, dashboard.py, social.py, other Python modules, static/ and content/. Do not upload the ZIP itself, or a separate enclosing folder.
2. Create a Railway project and deploy the GitHub repo. The Dockerfile installs dependencies and verifies the required files.
3. Open the service Variables and add:
```env
DISCORD_TOKEN=YOUR_NEW_XORA_DISCORD_BOT_TOKEN
GUILD_ID=YOUR_XORA_SERVER_ID
DASHBOARD_PASSWORD=YOUR_NEW_PASSWORD_AT_LEAST_16_CHARACTERS
SESSION_SECRET=YOUR_NEW_RANDOM_SECRET_AT_LEAST_32_CHARACTERS
DATA_DIR=/data
PORT=8080
```
Generate a new password and session secret independently in Windows PowerShell (run twice):
```powershell
$b = New-Object byte[] 48; [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [Convert]::ToBase64String($b)
```
Never commit actual tokens/passwords/keys or your .env. The dashboard uses a shared administrator password and signed HTTPS-only cookies. Share it only with authorized staff.
4. Attach a new persistent Railway volume mounted at **/data**; use **one replica**. SQLite (xora.sqlite3) and ticket transcripts must survive restart. Do not attach the EDR data volume.
5. Service Settings > Networking: generate an HTTPS public domain, set target port **8080**. Health check path is `/health`. Apply and deploy. Check deploy logs for "Logged in as".
6. Open the generated HTTPS domain and use DASHBOARD_PASSWORD to sign in. The PyNaCl/davey voice warning only concerns voice audio, not voice activity logs.

## 3. Configure your dashboard
- Tickets: use + Create ticket type to add your own workflows, choose separate categories and staff roles, high authority roles, ticket log channel, then save and publish the panel. Empty dropdown options mean a typed answer.
- Audit logs: choose default channel and per-event routes. Use private staff-only channels; transcripts and application answers contain personal information.
- Security: configure trusted members and trusted roles, thresholds and punishments. Bot-add and role-change protections can affect legitimate admins; test with live enforcement off first.
- Verification: select a manageable, non-moderator verified role and target channel. Save and publish. One-click is a role gate; the optional CAPTCHA has an extra code-selection step.
- Welcome: choose channel and edit content using {mention}, {username}, {server}.
- Announcements: set the Xora website HTTPS URL (left blank by default), edit official roster requirements and community guidelines, and paste your own emoji IDs if desired. Blank or unavailable IDs are omitted. Save before publishing. Use /sendrequirements, /sendguidelines, /sendwebsite.
- Social feeds: optional. Leave empty to use NotifyMe. Native integrations require X_BEARER_TOKEN, YOUTUBE_API_KEY for YouTube handles (UC IDs can use RSS), TWITCH_CLIENT_ID/SECRET, or authorized TikTok Display API tokens. The optional signed /api/social-event endpoint uses SOCIAL_WEBHOOK_SECRET (32+ characters). No social credentials are required for startup.

## Optional NSFW classification
Set OPENAI_API_KEY only if you want external AI-based NSFW detection; enable it in Security after adding the key. The classifier sends relevant message text and image URLs to the external provider. Explain this to members and test in log-only mode before enforcing any punishment. The other features do not need an OpenAI key.

## Commands and testing
/timeout, /kick, /ban, /warn, /opencase, /editcase, /closecase, /cases, /serverlock, /serverunlock, /sendticketpanel, /sendverification, /sendrequirements, /sendwebsite, /sendguidelines, /playchess, /chessmove, /chessresign, /8ball, /commands.

Local setup: install Python 3.12 and run `pip install -r requirements.txt`. Copy .env.example to .env set local values, DATA_DIR=./data and INSECURE_LOCAL_COOKIE=1 for local HTTP only. Run `python main.py`. For standalone tests: `python -m unittest -v test_core test_v2 test_v3 test_xora test_ticket_types test_ticket_integration`; JavaScript syntax: `node --check static/app.js`.

This package is a self-hosted project, not a live deployment. Test Discord permissions, ticket workflow, moderation protections, transcripts and webhook sends in a test server before production. Messages deleted before the bot observed them may not have recoverable content. Keep secure volume backups.
