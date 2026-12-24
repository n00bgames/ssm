# SSM — SEED Society Manager

An independent community analytics project for the society-development MMO [SEED](https://seed.game/). Early containerized prototype (v0.3.0): local finance and society-statistics analytics, with industrial progression planning intended for later iterations.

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

Open http://127.0.0.1:8765. Enter a stable name and the entity type (business or society), select your original ZIP export(s), and import. Use the **same entity name and type** for overlapping reports.

The image builds a dependency-free Rust worker, runs its unit tests, then runs Python integration tests with native mode required. Runtime uses an unprivileged account, read-only root filesystem, dropped capabilities, and local host port binding. Health endpoint: http://127.0.0.1:8765/health; a ready container reports `core: rust`.

## Updates and data preservation

Open **Updates** in the dashboard, then **Check GitHub**. SSM compares the running `VERSION` to the latest stable GitHub release; if no release exists it checks the official main branch's VERSION (development channel). A newer version offers the matching host installer and exact ref command. Download and launch it locally with the shown `--ref`. This is a deliberately user-initiated host update, not direct Docker access from an unauthenticated browser. No Docker socket, privileged helper, credentials or automated code execution is exposed to the dashboard. Only public version metadata leaves the instance; no entity or financial data are sent.

The installer backs up the running database using SQLite's consistent backup API into `/data/backups`, then checks out/builds the target release. The old running service is not replaced unless build/tests pass. If the new service fails health, the installer attempts an application-only rollback; it does not silently restore a database or undo schema changes. Backups remain private in the volume. For stopped deployments, make a separate backup before updates. Always keep an offline backup for important data. Main branch updates are not pinned release artifacts; tags are recommended once published.

Compose project name `ssm` and volume name `ssm-data` are stable across install directories and container rebuilds. Database and original archive bytes persist. Stop/restart with `docker compose down` or `docker compose up -d`. **Never run `docker compose down -v` for an upgrade.** To reuse an earlier v0.2 Compose volume, first inspect `docker volume ls` and stop its old service, then put `SSM_DATA_VOLUME=ACTUAL_OLD_VOLUME_NAME` in the new repo's ignored `.env` file or set the environment variable consistently; never assume the old volume name. Backup first. The database path remains `/data/seed.sqlite3`.

CLI examples against the same database:

```sh
docker compose run --rm --no-deps seed entities
docker compose run --rm --no-deps seed analytics --entity "Example Town" --kind society
```

Keep the unauthenticated local service on loopback. A public multiuser deployment requires additional authentication, authorization, and operational design.

## Development architecture and non-container mode

- **Rust** (`rust-core/`): checked-integer finance validation, full-row multiset reconciliation, terminal-hour versus historic overlap classification; future candidate for production/recipe graph algorithms and intensive simulations after profiling.
- **Python**: ZIP/CSV intake and schema checking, source provenance, SQLite transaction management, web API and CLI. Python orchestrates the native core via bounded stdin/stdout subprocess calls; no shell invocation. SQLite performs indexed relational aggregates.
- **HTML/CSS/JavaScript**: dashboard.
- **SQLite**: single-instance local persistent store; not a multi-user production database.

Python 3.11+ and Rust 1.85+ are needed to develop and test the native path without Docker. No Cargo registry dependencies.

```sh
cargo test --manifest-path rust-core/Cargo.toml --locked --offline
cargo build --manifest-path rust-core/Cargo.toml --release --locked --offline
python -m unittest -v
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
- Society: all overview metric time series, period changes, population events and mortality, most recent needs, skills, mood contributors and wealth distribution; resource stock snapshots and recorded production, gathering, use and decay totals.
- Browse and filter every time-indexed raw dataset (200 rows/page) and export up to one million filtered canonical rows per CSV. Category summary originals remain in the database; canonical categories are recalculated from transactions. All original rows, including duplicates, remain in each archived source.
- Select entity and tau range. No API key, remote service, or browser uploads to third parties.

## Limitations and next steps

An early local prototype, not a deployed multiuser service. Container configuration and Rust implementation have not been compiled or run in the local development workspace (Cargo and Docker unavailable). The GitHub CI and Docker build are the required native verification gates when available. Reference-mode regression and HTTP smoke passed. Entity names must be entered consistently; no rename or delete workflow yet. Unknown/incomplete windows are not verified from explicit export metadata. Historical revisions require manual adjudication, not currently exposed via UI. No production recipe data, forecasts, workforce scheduling, cross-entity consolidation, or permissions system yet. Resource flow totals capture only recorded events and are not a prediction of stock change. The statistical series retain nulls; aggregate rates and skills must not be interpreted as individual records. No exact real-time epoch is established. The project name is SSM (SEED Society Manager). An open-source license selection is pending maintainer approval; public repository visibility alone is not a license.

Real game exports, databases and secrets are private and excluded from version control. Synthetic tests only are bundled. No official affiliation with SEED is claimed.
