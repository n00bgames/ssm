# SSM Newsroom

Open **Newsroom** as the Host. The inbox, scans, archive and drafts are private. The dashboard generates story ideas from existing reports without a Discord connection. The optional relay below adds source material. It runs on the Docker host and needs no public endpoint, cloud AI account or other application.

## 1. Prepare the server

Install SSM 0.8.11 or later using the [installation guide](README.md). The relay needs Python 3.11 or later on the host and access to the same Docker Compose project as SSM. Use the account that runs the installation. From the checkout, verify that `docker compose ps seed` shows a healthy service.

Create dedicated private text channels. **The relay processes existing messages as well as new posts** in every mapped channel, including direct uploads and forwarded messages. Use fresh channels if you only want new material. Restrict who can post, obtain permission to use submissions and explain the retention and editorial process to contributors.

## 2. Configure a dedicated Discord bot

1. Create an application in the [Discord Developer Portal](https://discord.com/developers/applications). On its Bot page, enable **Message Content Intent**. Save your changes. Obtain the bot token and keep it private. Use a bot account only.
2. Install the app on your server with the bot scope. Grant **View Channel**, **Read Message History** and **Add Reactions** in the dedicated channels. It does not need Administrator, access to unrelated channels or membership in the original server. Check role and channel overrides.
3. In Discord, enable Developer Mode under User Settings → Advanced. Right-click the server and each destination channel to copy their IDs.

See Discord’s [message format](https://docs.discord.com/developers/resources/message), [intents](https://docs.discord.com/developers/events/gateway), [permissions](https://docs.discord.com/developers/topics/permissions) and [developer policy](https://support-dev.discord.com/hc/en-us/articles/8563934450327-Discord-Developer-Policy).

## 3. Add local configuration

Create the folder `private/newsroom` in the checkout. In a local editor, save the following structure as `private/newsroom/config.json` with your own values. Keep all IDs quoted. Remove any unused desk entries. Desk names are fixed, while the actual channel names are up to you.

```json
{
  "token": "REPLACE_WITH_BOT_TOKEN",
  "guild": "REPLACE_WITH_SERVER_ID",
  "channels": {
    "unn-newswire": "CHANNEL_ID_FOR_EDITIONS",
    "news-tips": "CHANNEL_ID_FOR_TIPS",
    "press-photos": "CHANNEL_ID_FOR_PHOTOS",
    "press-releases": "CHANNEL_ID_FOR_RELEASES",
    "editorial-ideas": "CHANNEL_ID_FOR_IDEAS"
  }
}
```

Limit file access to the relay account. On Linux use `chmod 700 private/newsroom` and `chmod 600 private/newsroom/config.json`. On Windows restrict the folder in Properties → Security. The relay reads this file directly. It needs no environment file. Verify `git check-ignore private/newsroom/config.json` prints the path. Never force-add private files or paste tokens into chat, command lines, logs or support tickets. Rotate any exposed bot token in Discord.

## 4. Check a delivery

Forward an authorized test message with two images into the wire channel. Forward the whole message to keep the pages together. In the checkout run:

```sh
python -I -B newsroom_relay.py --once
```

On Linux substitute `python3` for `python`. Sign in as Host and open **Newsroom → Inbox**. Expect one source, two images and a link to the destination post. Expand scanned text and check names, columns and figures against the pictures. The photo desk skips OCR. A successful or duplicate import gets ✅. A failed import gets ❌ when Discord allows reactions. Running the command again should leave one copy.

Run `python -I -B newsroom_relay.py` without the flag to poll every 90 seconds. Use only one relay per set of channels. It reads up to ten new messages per channel per pass and resumes using SQLite checkpoints. To start automatically, use Task Scheduler on Windows (At log on, absolute Python and script paths, arguments `-I -B "PATH_TO_CHECKOUT\newsroom_relay.py"`, no execution time limit) or your Linux service manager. Stop the process or disable its task to pause intake. Restart after updating the host script.

## Editorial workflow and limits

- The inbox accepts text, PNG, JPEG and WebP. Each message supports up to ten images, 16 MiB and 24 megapixels apiece, and 48 MiB combined after processing. Only Discord-hosted attachments are downloaded. External article URLs are not crawled.
- The original author is absent from a Discord forward. Supply photo credits separately. Forwarded snapshots do not reflect subsequent edits. Re-forwarding the same original to the same desk counts as a duplicate. Post corrections as new messages.
- Failed imports are retried up to five times. If nothing arrives, check the server ID, bot permissions, Message Content setting and Compose status. For unsupported media, post a new message with a supported file. A missing reaction can indicate a permission problem even after a successful import. Check SSM before reposting.
- Source text, message references, re-encoded images and OCR are stored in the SSM database and included in database backups. Archiving retains the source. Restrict backup access. Review rights before quoting or reproducing material.
- Refresh the inbox to regenerate local drafts. The freight desk examines completed Export Tax and Global Shipping records separately over the latest 90 tau of finance data. It ranks products by volume with at least two entries or 50 units. No player, business or transaction-party names enter freight drafts. Blank recipient fields cannot establish the destination. Other local pitches compare selected showcase metrics over up to eight observed days. Gossip is fictional and marked in the editor’s notes.
- **Copy draft** copies the headline and story. The editor’s evidence stays in the dashboard. No article is published automatically.

For a local test without credentials, run `python -m unittest test_newsroom_relay test_newsroom` after installing SSM’s Python requirements. Test fixtures are synthetic.
