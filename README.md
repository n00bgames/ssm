# <img src="brand/ssm-icon.svg" alt="" width="36" height="36"> SSM — SEED Society Manager

An independent community project for the society-development MMO [SEED](https://seed.game/). SSM combines finance and society analytics, Seedling profiles and schedules, and an optional [crafting and skill catalog](#crafting-machines-and-skill-progression).

The optional [Newsroom setup guide](NEWSROOM.md) covers private Discord intake, newspaper scans, in-character data stories and running your own relay. Only the Host can see sources or drafts.

## Android companion

The [Android WebView client](android/README.md) opens your live SSM installation with its existing sign-in, registration, demo and dashboard. On Android 8.0 or newer with an up-to-date WebView, tap the gear above the page to test and save a self-hosted HTTPS server. Each server keeps its own sign-in. Web updates appear the next time the site loads. The APK needs a network connection.

## Install on Windows or Linux

Prerequisites: Git and a running Docker Engine/Docker Desktop with a recent Docker Compose v2 supporting `up --wait`. Download the platform installer from [n00bgames/ssm](https://github.com/n00bgames/ssm) or the SSM dashboard. Run it from a terminal, outside the install checkout.

Windows (Command Prompt):

```bat
install.bat
```

Linux (Bash):

```sh
bash install.sh
```

The scripts clone the official repository into `%USERPROFILE%\ssm` or `$HOME/ssm`, fetch the requested version, build the container (including its Rust and Python test gates), start it, and wait for health. The default ref is the development branch `main`; for a published release use `--ref vX.Y.Z`. Use `--dir PATH` or `SSM_INSTALL_DIR` to specify a different installation directory consistently. They refuse to overwrite a non-repository directory or dirty checkout and do not force-reset local changes.

Alternatively, clone the repository and use Docker Compose directly:

```sh
git clone https://github.com/n00bgames/ssm.git
cd ssm
docker compose up --build -d
docker compose ps
docker compose logs -f seed
```

## Create the host and sign in

Until the first Host exists, the web application displays a setup notice and blocks registration, reports and uploads. There is no default password. Run setup from a trusted terminal in the installation directory after the service starts.

On Windows run `.\setup-host.bat`. On any Docker Compose host run the equivalent command below.

```sh
docker compose exec seed python setup_host.py --db /data/seed.sqlite3
```

Choose a username, optional email and a password of 9–256 characters. Password entry is hidden. Setup refuses to overwrite an existing host. For recovery append `--reset-password` to the same command, then enter the existing host username and a new password. This revokes that Host’s sessions. For a non-Docker installation use `python setup_host.py --db seed.sqlite3` with the same database path the server uses.

Refresh http://127.0.0.1:28467 and sign in with the username or email. Both identifiers are case insensitive. The host can open **Settings → Manage access** to create users, change roles, disable accounts and reset passwords. Email is a login identifier only. Users can change their own passwords. Changes to account details and passwords revoke that user's sessions.

### Registration and approval

Choose **Sign Me Up!** on the sign-in page. Enter a username, password, Cultivator name, society and main character name. Email is optional. The username and any email are reserved until a reviewer decides. Use the same credentials to return to the pending profile. Save the main Seedling’s details and an optional screenshot. Pending sessions can only work on their own application.

Open **Settings → Registration requests** to approve or reject an applicant. Reviewers can see the username and self-reported game identities. Verify those details before assigning a role. The queue covers the entire SSM instance.

| Reviewer | Ranks they can grant |
| --- | --- |
| Host | Guest, Citizen, Parliament, Leader, Host |
| Leader | Guest, Citizen, Parliament |
| Parliament | Guest, Citizen |

Only an existing Host can grant full Host access, and must confirm the applicant’s username. Approval creates the account and first Seedling, queues the portrait for separate Host image review and ends the pending session. Sign in again for member access. The society field does not grant report permissions. Rejection deletes the draft and releases the reserved identifiers. Earlier database backups can still contain application data.

### Grant access

- **Host** has full access to all businesses and societies, account management and software updates. Only the setup script can create the first Host. Additional Hosts require Host approval through registration.
- **Leader**, **Parliament**, **Citizen** and **Guest** each require a login. Each account has one role across the instance. These roles have no initial grants and do not inherit from one another.
- In **Report permissions**, pick a role or person, entity type and exact case-sensitive name. Choose an existing name or type one to authorize a first upload. Businesses and societies with matching names are distinct.
- **View reports** permits analytics, history, raw rows and CSV export for that entity. **Post reports** allows ZIP imports for it, independently of View. Both apply to all valid report types for the chosen entity. The host can import a new entity directly.
- **Allow** or **Deny** on a user overrides the role for that permission. **Use role** removes a personal exception and **Default** removes a role rule. Saved rules can be edited below the form. The server checks permissions on each request. Refresh the page to update selectors after a grant changes.

For example, allow Citizen to view a society, allow Parliament to view and post, then give one Citizen a personal Post grant. A business in that society requires its own rules. ZIP files lack a reliable entity ID, so check the selected target before uploading.

### Sections and profiles

The logo opens **Dashboard**. **Societies** and **Businesses** have separate report selectors and upload forms. Choose the correct section before importing.

- **Societies** supports a logo per exact society name. The Host can upload one before the first report. Grant **Manage society logo** to let another account change it. Anyone with access to that society can see its logo.
- In **Businesses** the Host can add a business or assign its owner to an active account. The owner and Host can select or clear a society. Only accessible societies appear. Grant **List society for business assignment** to make a society and logo available without granting report access. Ownership and society links never grant report access.
- **Jobs** saves reusable schedules privately to your account. Enter a job title and a business name, pick the days and hours, then paste a priorities block from SEED’s scheduler. Use **Add shift** for different times or priorities. Select a shift on the weekly calendar to see its priorities alongside the JSON. **Copy** puts only the selected block on the clipboard for pasting back into SEED. Saving a job leaves Seedlings, business records and shared scheduler names unchanged.
- **Government** lets Hosts and leaders with report access to that society set its government type and define positions and duties. **Departments** groups Seedlings and Cultivators by department and position. Members can link their own jobs to their assignments. The directory shows the job title and business. The schedule stays private.
- In **Departments**, select a department and use **Add position** to define a title and optional duties. Each department has its own titles. A member can hold both a department position and a government position. Removing a position leaves memberships and jobs in place.
- Hosts and leaders with society report access can choose **Appoint manager** on a member to let that account create, edit, remove and assign positions within that department. **Revoke manager access** or unassign the member to end that grant. If the same account has multiple manager assignments, revoke each one to remove all access. Titles alone confer no permissions. Membership changes, manager appointments and government positions remain with Hosts and authorized leaders.
- In **Departments**, managers and assigned members can import finance ZIPs, select a snapshot and review balances, categories, daily flows and transactions. Each ZIP stands alone to avoid adding overlapping periods. SSM omits sender and recipient names and keeps these snapshots separate from society and business accounts.
- **Market** shows Local and Global buy and sell orders to all signed-in members. Hosts can grant **Upload market CSV** by society to an account or role independently of report access. [CSV format for scanners](MARKET_CSV.md).
- **Seedlings → My businesses** lists businesses owned by the signed-in user. Choose **Assign Seedling** to link an existing or new Seedling and record its role. The editor supports multiple businesses, age, stage of life, society, skills, perks, preferences, relationships, jobs, schedules and notes. Transferring ownership leaves existing assignments as private history.
- Each account can maintain up to 100 private profiles. **Export JSON** saves a single SSM profile without the portrait. **Import SSM profile** creates a new record from this format (128 KiB maximum). Any linked businesses must belong to the importing account. This format is specific to SSM.
- **User** shows your account details and image. You can also copy a portrait from a Seedling card. Uploads accept a still PNG, JPEG or WebP up to 5 MiB and 16 megapixels. SSM saves a PNG up to 512 pixels on each side. Profiles and images are included in SQLite backups.
- **Settings → Login showcase** is Host-only and starts empty. Expand a business or society, review its values, check the metrics to make public and save. Repeat per entity. Each sign-in page load picks one configured entity at random and displays its approved logo, if available, alongside its name and selected metrics. A pending replacement stays private until approved. Visitors can reload to see other selections. Totals cover the full reconciled transaction history. Balance and society statistics use the latest observation. Values refresh after imports. **Remove from showcase** stops displaying that entity.

### Hosting notes

Passwords use salted scrypt. SSM stores session token digests in the database and expires sessions after 12 hours. Sign-in throttling runs in memory per server process. Keep the published port on loopback. For remote use, terminate HTTPS at a trusted proxy, reject POSTs whose Origin differs from the exact public origin, forward the validated Origin and Host as the loopback values, and set X-Forwarded-Proto to https for secure cookies. Preserve the X-SSM-Request header. Keep the database, backups, Docker access and server CLI private. Local database and CLI access bypass web permissions.

For future features, add capability keys to `ssm_auth.CAPABILITIES`, enforce them with `require` at each corresponding server route and add allow/deny tests. The permission editor reads the registry. New capabilities start denied for non-hosts.

The image builds a dependency-free Rust worker, runs its unit tests, then runs Python integration tests with native mode required. Runtime uses an unprivileged account, read-only root filesystem, dropped capabilities, and local host port binding. Health endpoint: http://127.0.0.1:28467/health; a ready container reports `core: rust`.

## Updates and data preservation

Sign in as the Host and choose **Settings → Updates → Check GitHub**. The dashboard compares the running commit with the current tip of [main](https://github.com/n00bgames/ssm/tree/main), even when VERSION is unchanged. Review the linked commit and choose **Deploy** to confirm. An image built without a revision shows “unknown revision” until the next tracked deployment. Checking alone never starts an update.

### Enable dashboard deployments

On the Docker host, use Python 3.11+ with Git and Docker Compose available. From the trusted SSM installation directory, start one instance of the helper under the account that manages Docker.

```sh
python host_update.py --watch
```

Keep it running or launch it at sign-in. It waits for a Host request through Docker Compose exec. It opens no network port and the web container has no Docker socket or Git credentials. Stop the helper to disable dashboard deployments. For a one-time terminal deployment, use `python host_update.py --deploy` with SSM running. The original installers remain available for manual installs and tagged releases.

The helper trusts the official main branch to supply application and deployment code. Use a dedicated, clean installation checkout with the official HTTPS origin and the same Compose project and data volume as the running service. Keep write access to the checkout restricted. The helper independently fetches main, verifies the selected commit and only fast-forwards from main or an installer-created detached checkout. A changed target requires a fresh check. Local edits and divergent history block deployment.

SSM builds and tests the image while the previous container runs, backs up SQLite under `/data/backups`, then restarts just the SSM service. A failed health or revision check triggers an attempt to restore the previous image. The checkout stays at the fetched revision. Database migrations are not reversed. Check `private/updater.log` on the host for helper errors. Restart the helper after updates to its own code.

The installer backs up the running database using SQLite's consistent backup API into `/data/backups`, then checks out/builds the target release. The old running service is not replaced unless build/tests pass. If the new service fails health, the installer attempts an application-only rollback; it does not silently restore a database or undo schema changes. Backups remain private in the volume. For stopped deployments, make a separate backup before updates. Always keep an offline backup for important data. Main branch updates are not pinned release artifacts; tags are recommended once published.

Compose project name `ssm` and volume name `ssm-data` are stable across install directories and container rebuilds. Database and original archive bytes persist. Stop/restart with `docker compose down` or `docker compose up -d`. **Never run `docker compose down -v` for an upgrade.** To reuse an earlier v0.2 Compose volume, first inspect `docker volume ls` and stop its old service, then put `SSM_DATA_VOLUME=ACTUAL_OLD_VOLUME_NAME` in the new repo's ignored `.env` file or set the environment variable consistently; never assume the old volume name. Backup first. The database path remains `/data/seed.sqlite3`.

CLI examples against the same database:

```sh
docker compose run --rm --no-deps seed entities
docker compose run --rm --no-deps seed analytics --entity "Example Town" --kind society
```

Back up the database before upgrades. Older versions without access control will expose stored reports if restored to a network-facing service.

## Development architecture and non-container mode

- **Rust** (`rust-core/`): checked-integer finance validation, full-row multiset reconciliation, terminal-hour versus historic overlap classification; future candidate for production/recipe graph algorithms and intensive simulations after profiling.
- **Python**: ZIP/CSV intake and schema checking, source provenance, SQLite transaction management, web API and CLI. Python orchestrates the native core via bounded stdin/stdout subprocess calls; no shell invocation. SQLite performs indexed relational aggregates.
- **HTML/CSS/JavaScript**: dashboard.
- **SQLite**: single-instance local persistent store; not a multi-user production database.

Python 3.11+ and Rust 1.85+ are needed to develop and test the native path without Docker. No Cargo registry dependencies.

```sh
python -m pip install -r requirements.txt
cargo test --manifest-path rust-core/Cargo.toml --locked --offline
cargo build --manifest-path rust-core/Cargo.toml --release --locked --offline
python -m unittest -v
python setup_host.py --db seed.sqlite3  # first run only
python seed_analytics.py serve
```

The Python adapter locates the built Rust binary automatically. `SEED_CORE_BIN` can point to an explicit executable; `SEED_REQUIRE_RUST=1` prevents missing-native fallback. Without Rust, native-independent development uses the existing Python reference validators; that is not the container deployment path.

CLI access outside the container:

```sh
python seed_analytics.py import path/to/export-day100.zip --entity "Example Town" --kind society
python seed_analytics.py entities
python seed_analytics.py analytics --entity "Example Town" --kind society
```

Supply `--end-day` for a nonstandard report filename. CLI analytics accepts `--start` / `--end` in simulation hours, not tau. The UI range uses inclusive sim days. Use `--db path.sqlite3` before the subcommand for a separate database.

## Current capabilities

- Read finance and society statistics ZIPs, validate all member headers, numeric fields, simulation times and internal financial totals, and store source rows and compressed source exports for provenance.
- Reimport identical ZIPs idempotently; reconcile overlapping coverage while preserving identical transaction and resource row multiplicity. Later report coverage wins; accept older terminal-hour revisions, reject unexpected historical revisions or same-ending-time conflicts rather than silently guessing. Individual report coverage inferred from the 90-tau filename convention and maximum observed sim_hour.
- Finance: income, expenditure, net cash flow, opening/closing balance, category, counterparty, resource trades and weighted unit values, daily cash flow, daily balance and daily resource unit values.
- Society reports show overview trends, population events and mortality, skills, mood contributors, wealth distribution, resource stock and recorded production, gathering, use and decay.
- **Workforce & needs → Needs and consumption** ranks needs by mean daily satisfaction. The fraction counts daily snapshots showing at least one crisis over snapshots with a recorded crisis count. Choose a need and a resource to compare satisfaction, crises and recorded units used. Resource use can include manufacturing. A shared date does not establish a cause.
- **Healthcare → Medical consumption and stock** ranks recognized supplies by units used. Select one to compare use, production and inventory with society-wide health thoughts. A thought is not a unique patient or a treatment.
- Both panels follow the report dates. Use the time window to narrow the charts, move the cursor or slider to inspect a tau, or expand **Daily values**. The last snapshot per tau supplies needs, mood and stock. Activity totals include repeated use rows. Blank readings stay unknown. Activity hours count distinct hours with any recorded production, use, gathering or decay. The 24-hour option ends at the last tau with all 24 hours represented. Earlier gaps remain visible.
- Browse and filter every time-indexed raw dataset (200 rows/page) and export up to one million filtered canonical rows per CSV. Category summary originals remain in the database; canonical categories are recalculated from transactions. All original rows, including duplicates, remain in each archived source.
- Select entity and tau range. The dashboard uploads reports to the SSM server you are using. All users of that instance share its database.

## Hospital Stock

Open **Societies → Healthcare → Hospital Stock**. Select a linked record, choose the **Export stock CSV** file from the SEED Medical Supplies Scanner (SMSS), preview the quantities and confirm **Import snapshot**. The CSV does not identify its destination. Each saved snapshot belongs to one record in the selected society. Use the import date selector to revisit older counts. Removing the latest snapshot restores the previous one.

The UTF-8 CSV uses **Supply, Type, On hand, Status**. Include one row per supply. Type is Medication, First Aid or Equipment. Use In stock for positive whole quantities and Missing for zero. Limits are 500 rows and 128 KiB. Reimporting the same latest count leaves totals unchanged. Unlisted items are unknown. Filter by supply type, name and stock status. These scans remain independent of society statistics and the report date filter.

Readers need View reports for the selected society. Its stockpile managers can import society counts. Business records and their buildings also require access to the business, with business stockpile permission for changes. Buildings follow their lot's access rules. Private buildings, Seedlings and Cultivators are available only to their owner. Hosts can manage shared inventories. Check the visibility message before importing.

## Item icons

Tables display the installed crafting catalog's icons alongside supply, resource and item names. A muted package marks unavailable or ambiguous artwork. Matching ignores case and extra spaces and handles scanned milliliter labels. Names, quantities, sorting and CSV exports stay unchanged. The public demo uses original example illustrations. Catalog data via [TacoSeed](https://seed.tacobuild.com/). SEED game data and images belong to Klang.

## Society stockpiles

Open **Societies → Stockpiles** with access to the society’s reports. Import a society statistics ZIP to populate the supply list. Select a supply to view its history and set a shared minimum and target. The Host can delegate **Manage stockpile targets** to a role or person with **View reports** for that society. Removing a target preserves inventory history. Deleting a society removes its watchlist.

The 7, 30 and 90 tau windows end at the latest stock snapshot within the selected report dates. SSM uses the final snapshot of each tau. It treats an absent item as unknown. Net change per tau uses the first and last quantities divided by elapsed simulation time. A declining trend needs at least three readings covering half the window to estimate time to depletion. The estimate assumes the same net decline continues. Check **Resources** separately for recorded use, production and decay.

**To restock** is the positive difference between target and observed stock. If inventory trails the latest imported society report in the selected range by 48 simulation hours or more, SSM pauses recommendations. Dates refer to imported game time. The demo has a fictional clinic shortfall at `/demo/#societies?tab=stockpiles`.

## Business branches and inventory

For a full branch count, choose **Export business CSV** in SEED Scanners and select one location. In SSM go to **Businesses → Stockpiles**, select the branch and use **Import business CSV**. Review all containers, edit split or overlapping groups and set the count date. Save a draft or confirm the review and finish the count. Only finished counts update stock totals. The screenshot and manual entry options remain available.

The UTF-8 business file requires **Container, Supply, Quantity**. Optional columns are **Location, Load, Capacity**. Use one row per stack. Repeated item rows count separately. Give distinct containers unique names and keep load and capacity consistent within a container. One file covers one location, up to 2 MiB, 100 containers and 200 stacks per container. Use the medical totals file only in Hospital Stock.

Open **Businesses → Branches & stock**. The Host can grant **View reports** and **Manage branches, counts and targets** for a particular business. Its branches share those permissions. A business owner or linked society does not automatically gain report access. Only the Host can delete a branch.

1. Add a branch with a name and optional location. Select **New count** and enter the Avesta year and tau (1–24) or the absolute tau used in reports. SSM uses year × 24 + tau − 1. Each branch has one count per tau. Use **View containers** to correct or continue an existing count.
2. Name each physical container separately. Upload multiple PNG, JPEG or WebP screenshots of that container or paste screenshots one at a time. Crop each image to the open inventory panel, including the white numbers on black badges. Use up to 8 MiB and 12 megapixels per image. For another platform choose **Add container**.
3. Each scan saves the count as a draft. Use **Save draft** for subsequent edits. Only that business’s inventory editors can review drafts. The server processes screenshots locally and keeps reduced review copies in the draft (up to 100). Crop out private details before uploading. Finishing or deleting the count removes those copies from the record. Earlier database backups may still contain them.
4. Correct item names, quantities, current load and maximum capacity before confirming. Shared icons can represent several items. Without the catalog, type names manually. Remove overlaps between sections and add missing stacks. Load measures occupied space, which can differ from the number of units. If a crop omits the capacity bar, leave unknown values blank.
5. **Finish count** makes reviewed stock available to business report viewers and includes it in trends. Record zero explicitly for an empty item. A container with no stacks requires zero load. Missing items remain unknown.

Select an item to set the branch minimum and target. **Business totals** combines each branch’s latest finished count in the report range. Check the dated columns for incomplete coverage and mixed dates. The table shows recorded units only. Finance exports lack inventory snapshots, and business counts never change a society’s stock. The read-only demo at `/demo/#businesses?tab=stockpiles` includes two fictional branches.

## Limitations and next steps

SSM runs on a single server. See [GitHub Actions](https://github.com/n00bgames/ssm/actions/workflows/ci.yml) for the latest build results. Enter entity names consistently because renaming is unavailable. Export metadata can leave reporting windows incomplete. Historical revisions require manual review. Crafting uses snapshot recipes. Progressions can account for recorded inventory. Resource totals reflect recorded events only. Aggregate rates and skills describe the society as a whole. No exact real-time epoch is established.

Real game exports, databases and secrets are private and excluded from version control. Synthetic tests only are bundled. No official affiliation with SEED is claimed.

## Crafting, machines and skill progression

Open **Crafting** after signing in to browse items, compare recipes and machines, and follow prerequisite skills and training books. Enter the number of units you need to see whole batches, materials, surplus and base times. Expand an ingredient to plan that step separately. The public demo uses fictional data.

### Plan a production chain

Open **Crafting → Progressions** and pick an item or machine. You can also choose **Plan full progression** on its detail page. Enter a quantity, then open a step to see its inputs, station, skill prerequisites and which of your Seedlings qualify. **Tree** traces each branch. The step numbers point to shared batches in the build order.

- **Materials** combines demand before rounding up whole batches. It lists surplus, byproducts and chance outputs separately. Plans start with no inventory deductions.
- **Machines** assumes you have the workstations. Select **Build first** to include one copy of a station and its production chain. Check the warnings for equipment you must supply to break a circular dependency.
- **Skills** shows the highest required levels across the plan. Different Seedlings can cover different steps.
- **Routes** lets you choose alternate recipes and compatible workstations. Review the new totals after switching. Times assume sequential work at catalog speeds. Choices last until you reset the plan or reload the page.

In **Explore demo**, try five units of Basin Tea. Select **Build first** for the Tea Kettle to see how equipment changes the shopping list. This example uses fictional materials.

### Plan with inventory

Choose one society or business branch under **Inventory source**. You need permission to view its reports. SSM uses the latest society snapshot or the selected branch’s latest finished count. Drafts, other branches and business-wide totals stay separate. Use **Refresh** after an import. If the snapshot trails the latest report or finished count by at least 48 simulation hours, deductions pause until you opt in. A dash means the snapshot has no reading for that item. Ambiguous and unmatched names are listed separately and excluded.

Enter the **total target** you want on hand. SSM subtracts existing finished units, then applies available components and raw materials once before rounding each batch. Under **Inventory**, set **Use up to** to limit an item or enter zero to exclude it. You can also protect watchlist minimums for inputs. The plan never reserves supplies or changes recorded counts.

From **Stockpiles**, open a watched item below target and choose **Plan restock** to carry over the source and total target. This shortcut requires a current reading and a unique catalog match with a recipe. In the demo, Willow Basin has two of the five Basin Teas it wants. Its Pressed Leaf and Willow Bud stock leaves seven more buds to gather.

### Seedling planner

Open **Seedlings → Seedling planner** for a new build, or choose **Plan** on a saved Seedling. To test a file, choose **Export JSON** on the Seedling card, then **Start → Import profile or plan** in the planner. Use **Skills & perks → Scan skills** to review in-game screenshots. Profiles omit base stats, so enter them separately if known. Use **Review → Save plan JSON** to keep a local copy before leaving. Reopen this file in the planner. It cannot overwrite a roster profile.

The planner accepts single SSM profiles and plans up to 512 KiB in the browser. It keeps only the name, skills, earned perks, base stats, interests and target. Protect these files as personal data. There is no verified direct game JSON import.

SSM estimates fit using recorded skill levels and the stats checked by activities, treatments and recipes. Each recommended build spends 18 physical and 18 mental points. The target of six for frequently checked stats is a planning assumption. Select a vocation for the evidence, prerequisites and training recipes. Interests and perk effects are reference notes. The game decides actual outcomes.

Hosts can optionally supply player observations alongside the extracted data in `game_data/planner-interests.json`. For example, `{"Origami":{"skills":["Folding"],"perks":{"Crisp":"Sharper folds"}}}` links a fictional interest to a skill by display name. Only include information suitable for signed-in users. Rebuild the catalog after changes.

### Scanning interests as a Host

1. Open **Seedlings → Scan interests**, enter an interest and choose **Open draft**. An existing interest opens with its current entries.
2. Paste cropped PNG, JPEG or WebP screenshots or select several at once. Capture the associated perk grid, each perk detail including **Effects**, and the contributing activities. Use the panel type selector if automatic detection misses the layout.
3. For a sweep in a supported desktop browser, choose **Choose window** and share the game window. Draw a rectangle around the panel, select **Record selection** and pause on each view for about two seconds. Keep the panel visible and in the same place. Stop sharing before switching windows or moving the panel. The browser sends changed, steady crops to your SSM host for OCR. This uses no audio and saves no recording. Crops must be at most 8 MiB and 3 megapixels each.
4. Check the text and resolve conflicts. Repeated labels across frames count once. Use the route count to distinguish multiple workstations from overlapping captures. **Publish to planner** replaces the selected interest for signed-in members, including any entries you removed. Closing discards unpublished edits.

SSM saves reviewed text to SQLite alongside other backed-up data. Published edits take precedence over the corresponding interest in a rebuilt catalog. The demo uses separate data. Refresh other open planner pages to see changes.

### Installing the game catalog

The repository and Docker image exclude SEED game data and artwork. Visit [TacoSeed’s SEED Tools](https://seed.tacobuild.com/) for game information and data access. The [Game Data API reference](https://seed.tacobuild.com/resource/api) describes TacoSeed’s separate, key-based API. SSM currently imports the extracted files shared by TacoSeed and does not call the API.

1. Obtain a SEED data snapshot you have permission to use. Extract it under `game_data` in the checkout. The importer expects `game_data/staticdata/repositories`. Keep `subprojects` alongside `staticdata` for icons and include `DELETED_FILES.txt` when supplied.
2. With the SSM container running, use Python 3.12 or later on the host. Install the Python dependencies in a virtual environment with `python -m pip install -r requirements.txt`.
3. From the checkout run `python ssm_crafting.py game_data --docker`. For a native server replace `--docker` with `--directory PATH`, where PATH is the directory containing the SSM database.
4. Reload SSM. All signed-in roles can browse the installed catalog. Repeat the import after updating the snapshot.

The importer reads extracted files only. It saves `crafting-catalog.json` and `crafting-icons/` beside the database. Keep the source snapshot privately so you can regenerate these files after a restore. SQLite backups contain the database only.

## Attribution

Thank you to [TacoSeed](https://seed.tacobuild.com/) for sharing the SEED game data used as a reference for SSM.

All SEED game images and data, including information about items, recipes, activities and skills, are the property of Klang. SSM’s open-source license covers the application code and does not grant rights to Klang’s game content.

## License

SSM is licensed under the [GNU Affero General Public License, version 3](LICENSE).
