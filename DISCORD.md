# Optional SSM Discord commands

SSM 0.8.13 includes a signed HTTP interaction listener. It runs separately from the site and the Newsroom relay. It does not read chat, contact a model, post stories or require a bot token at runtime. You can use a dedicated Discord application or share a callback with an existing bot you operate.

## Operator setup

1. Deploy SSM first. Use a test guild and an application installed there with application commands enabled. Follow the [Discord interaction guide](https://docs.discord.com/developers/interactions/overview) and [command reference](https://docs.discord.com/developers/interactions/application-commands). Restrict command use to the intended guild and channels.
2. Put these values in a local ignored `private/discord.env`. Replace every placeholder. The public key is the application verification key, not a token. Do not put a Discord token in this file.

```dotenv
DISCORD_APPLICATION_ID=application_id
DISCORD_PUBLIC_KEY=hex_public_key
DISCORD_GUILD_ID=guild_id
SSM_SITE=https://ssm.example.org
DISCORD_ROUTE=/interactions
```

3. Run the same tested image with a separate container and the same database volume. Change the volume name for a custom installation. The listener needs write access for pairing, replay protection and skill edits. Do not expose Docker or a host directory to the container.

```sh
docker run -d --name ssm-discord --restart unless-stopped \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --env-file private/discord.env -p 127.0.0.1:28468:28468 \
  -v ssm-data:/data --entrypoint python ssm:local ssm_discord.py
```

4. Proxy only the exact Discord callback path over HTTPS to the listener. Preserve the raw body and signature headers. For a new bot, set that public URL in Discord's developer portal. A valid signed ping receives a pong. For an existing bot set `DISCORD_ROUTE` to its exact callback path, `DISCORD_HOST` to its public hostname and `DISCORD_UPSTREAM` to the original trusted internal host and port. Avoid routing back to the public gateway. Keep the original backend as a connection-failure fallback. The listener verifies signatures and serves pings and SSM commands. Other signed interactions pass unchanged to the original backend. Test before switching traffic. Never log request bodies or interaction tokens.
5. Generate the command definition using `python -c "import json,ssm_commands as c; print(json.dumps(c.MANIFEST))"`. Check for an existing global or guild command named `ssm`. Register only this JSON object through the application's authorized installer using POST to `/applications/{application.id}/guilds/{guild.id}/commands`. Never bulk replace other commands. Check the response against the manifest and try `/ssm help`. On upgrades recreate the listener with the new image and update the single guild command when its definition changes. To remove, delete just the SSM guild command by ID, restore the original callback route and stop the listener.

## Member workflow

The existing `/ssm alerts` command also checks shared stockpile targets for the selected society or up to five branches of a business with reports. It reports empty supplies, quantities below minimum, projected depletion within seven tau and missing readings. Only finished counts contribute. Run it on demand. Update the listener image alongside the website to pick up the new calculation.

- **News** and **help** need no SSM account. Other data requires pairing. Generate a code in **User**, use `/ssm link` privately within five minutes and refresh User to verify the Discord ID. Never share a code. Unlink in either place. Password changes and disabling accounts revoke pairing. Revoke links after restoring old backups if access changed.
- **Reports** lists authorized entities. Use the exact name for trends, compare, economy, trade, jobs, population, alerts and healthcare. Optional kind disambiguates names. Windows run from 1 to 90 tau, default 7, through the latest report for that entity. Check coverage before comparing totals. No sender or recipient names are returned.
- **Catalog** commands item, machine, recipe, materials, progression and craftable require locally installed game data. Game data belongs to Klang and is provided via [TacoSeed](https://seed.tacobuild.com/). Use item or skill IDs for ambiguous names. Materials stop at ambiguous branches and uncertain outputs.
- **Seedlings** gives personal record numbers and Cultivator names. Skill list, set, confirm and undo work only on your own records. Review the preview before confirming. Undo also requires confirmation. Changes affect SSM only. Pending edits expire after five minutes. Skill histories are stored in the private database.
- Replies are ephemeral. Discord processes command parameters and results. Use the website for information you do not want sent through Discord. The demo has no pairing routes. Keep databases, backups, deployment configuration and private catalogs out of source control.
