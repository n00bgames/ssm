# SSM Newsroom

Open **Newsroom** as the Host. The inbox, scans, archive and drafts are private. The dashboard generates story ideas from existing reports without a Discord connection. The optional relay below adds source material. It runs on the Docker host and needs no public endpoint, cloud AI account or other application.

## Public newspaper issues

In SSM 0.8.13 or later, the Host opens **Newsroom → Issues**. Enter a title and an optional description, then select one PDF or add PNG, JPEG or WebP pages in reading order. Use Earlier and Later to move pages. The first page becomes the cover. Each upload accepts up to 24 pages and 32 MiB total, with a 24 megapixel limit on each still image.

**Save private draft** renders a fixed copy of the pages. Check **Preview** at full size, including art permissions, names and private information visible on the pages. Keep your source files separately. SSM stores rendered JPEG pages and thumbnails in database backups. Links, searchable PDF text and original metadata are discarded.

**Publish** makes the entire edition public without login at `/issues/<id>`. The latest edition appears on the sign-in page and Dashboard. Older issues remain at `/issues`. Readers can zoom or print to PDF. The optional [Discord commands](DISCORD.md) include `/ssm news`. Withdrawing removes public access and restores the previous front-page issue. Copies people have already saved remain outside SSM. Only drafts can be deleted. For a correction upload a replacement and withdraw the old edition.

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

## Local reporters and editor

The optional host worker uses local Ollama and its installed `dolphin-mistral:latest` model. It runs one assignment at a time with separate reporter and editor calls. No external API key is needed. Keep Ollama on loopback, use a local model, and run the worker only on a trusted host. The worker reads private sources and runs the model on the CPU. It requests no tools or external services.

1. Install Ollama on the Docker host, start it, and install the model with `ollama pull dolphin-mistral`. Check `ollama list`.
2. In the checkout run `python -I -B editorial_worker.py` to process the existing queue once. Use `python3` on Linux. To keep checking every three minutes, run `python -I -B editorial_worker.py --watch` in a single background process. You can use a separate sign-in task like the relay above. Restart this worker after changing its code.
3. Visit **Newsroom → Editorial desk** and refresh. Each unarchived submission with text or scanned pages is eligible, except press photos. The worker also covers datafeed ideas. Each distinct evidence snapshot produces one private draft. Source edits or changed metrics can produce follow-ups. Identical inputs are skipped. Archiving stops unprocessed assignments and retains existing drafts.
4. Open **Staff & memory** to see each beat and save continuing guidance. The database retains stories, editorial decisions and notes. The worker uses up to four recent stories per reporter and four across all beats for the editor. Memory is context for writing, never evidence or training data. Use **Inbox** for original scans.
5. Compare the draft with its evidence. The editor can recommend, hold or pass over a story. Local checks flag some unsupported claims. Models and scans can still be wrong. The Host can select, hold, reject or reopen a story. Nothing here publishes an article. Selection and notes persist in SQLite and its backups.

### Refresh a data story

On the **Editorial desk**, choose **Reanalyze** on an SSM data story. The Host can check an existing draft against the latest imported figures, even if it has dropped out of the top pitches. The desk matches the original metric and entity or freight category and product. It reports unchanged figures, missing sources and existing matches without requesting duplicate copy. Tips and newspaper scans have no statistics feed.

The local reporter and editor handle requests ahead of ordinary inbox assignments. You can leave the page while they work. Use **Cancel update** to keep the current draft. If the figures change during drafting, the worker checks again. A successful update keeps the story number, saves the old text, evidence and decision under **Previous drafts**, and returns the new version to Pending. Review it before selecting it again. Published issues stay unchanged.

If the queue appears idle, verify the local Ollama service and model, run the one-shot command in a terminal, and check Docker access. An incomplete model response can leave a manual review notice in the queue.

## Make a newspaper proof

Open **Forge Neo · Art direction** under a story. Choose a starting preset for DreamShaper XL Turbo or Juggernaut XL Ragnarok. Adapt the scene, then copy the prompts into your image tool and use the displayed sampler, schedule, dimensions, steps, CFG and seed. The presets are suggestions. Models and generated artwork stay on your machine. Do not put private material into third-party tools.

Use **Select for paper** and open **Press preview**. Until there are selections, the preview displays recommendations as a sample. Choose an illustration or screenshot per story, check rights and credits, and use **Make lead** to put a story first. Click the masthead, headlines, bylines, captions and body copy to edit them. Print or save to PDF before navigating away. These layout changes and images live in the current browser view. The editing tools are hidden in print. The original private drafts remain unchanged.

## Editorial workflow and limits

- The inbox accepts text, PNG, JPEG and WebP. Each message supports up to ten images, 16 MiB and 24 megapixels apiece, and 48 MiB combined after processing. Only Discord-hosted attachments are downloaded. External article URLs are not crawled.
- The original author is absent from a Discord forward. Supply photo credits separately. Forwarded snapshots do not reflect subsequent edits. Re-forwarding the same original to the same desk counts as a duplicate. Post corrections as new messages.
- Failed imports are retried up to five times. If nothing arrives, check the server ID, bot permissions, Message Content setting and Compose status. For unsupported media, post a new message with a supported file. A missing reaction can indicate a permission problem even after a successful import. Check SSM before reposting.
- Source text, message references, re-encoded images and OCR are stored in the SSM database and included in database backups. Archiving retains the source. Restrict backup access. Review rights before quoting or reproducing material.
- Refresh the inbox to regenerate local drafts. The freight desk examines completed Export Tax and Global Shipping records separately over the latest 90 tau of finance data. It ranks products by volume with at least two entries or 50 units. No player, business or transaction-party names enter freight drafts. Blank recipient fields cannot establish the destination. Other local pitches compare selected showcase metrics over up to eight observed days. Gossip is fictional and marked in the editor’s notes.
- **Copy draft** copies the headline and story. The editor’s evidence stays in the dashboard. No article is published automatically.

For a local test without credentials, run `python -m unittest test_newsroom_relay test_newsroom` after installing SSM’s Python requirements. Test fixtures are synthetic.
