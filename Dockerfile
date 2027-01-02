# Native computational core: no network Cargo dependencies.
FROM rust:1.85.1-bookworm AS rust-build
WORKDIR /build
COPY rust-core/Cargo.toml rust-core/Cargo.lock ./
COPY rust-core/src ./src
RUN cargo test --locked --offline && cargo build --release --locked --offline

# The web adapter and SQLite store remain lightweight Python.
FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    SEED_REQUIRE_RUST=1 SEED_CORE_BIN=/usr/local/bin/seed-core
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
ENV OMP_THREAD_LIMIT=1
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY ssm_profiles.py ssm_showcase.py ssm_delete.py charts.js sections.js sections.css ./
COPY healthcare.js ssm_healthcare.py ssm_hospital.py scheduler.js ./
COPY ssm_scan.py scan.js test_scan.py ssm_interests.py interest-scanner.js ./
COPY ssm_demo.py ssm_backup.py ./
COPY ssm_newsroom.py ssm_pitches.py test_newsroom.py ./
COPY ssm_editorial.py editorial_worker.py test_editorial.py ./
COPY ssm_issues.py issues.js issues.css test_issues.py ./
COPY ssm_stockpiles.py stockpiles.js test_stockpiles.py ./
COPY ssm_projects.py projects.js test_projects.py ./
COPY ssm_jobs.py jobs.js ./
COPY ssm_government.py government.js ./
COPY ssm_market.py market.js ./
COPY ssm_branches.py ssm_stock_scan.py branches.js test_branches.py ./
COPY ssm_properties.py properties.js test_properties.py ./
COPY ssm_maps.py maps.js map-pins.js map-import.js map-stitch.js test_maps.py ./
COPY sam-sweep.js map-studio.js map-light.js ./
COPY ssm_overview.py ssm_production.py production.js test_production.py ./
COPY ssm_discord.py ssm_commands.py test_discord.py ./
COPY ssm_crafting.py ssm_icons.py test_crafting.py crafting.js progressions.js planner.js ./
LABEL org.opencontainers.image.title="SEED Society Manager" org.opencontainers.image.source="https://github.com/n00bgames/ssm"
COPY --from=rust-build /build/target/release/seed-core /usr/local/bin/seed-core
COPY brand/ssm.svg brand/ssm-icon.svg brand/favicon.ico brand/production-example.png ./brand/
COPY login.html setup_host.py ssm_auth.py ssm_deploy.py test_access.py ./
COPY ssm_registration.py test_registration.py pending.html ./
COPY seed_analytics.py seed_native.py seed_web.py dashboard.html ssm_update.py VERSION install.sh install.bat test_seed_analytics.py test_seed_native.py test_ssm_update.py ./
# Runs application regression tests through the real Rust binary; any missing
# or incompatible worker fails the image build rather than falling back.
RUN python -m unittest -v && groupadd --gid 10001 seed && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin seed \
    && mkdir -p /data && chown 10001:10001 /data
USER 10001:10001
ARG SSM_REVISION=""
ENV SSM_REVISION=${SSM_REVISION}
LABEL org.opencontainers.image.revision=${SSM_REVISION}
EXPOSE 28467
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request,json; r=json.load(urllib.request.urlopen('http://127.0.0.1:28467/health',timeout=3)); assert r['status']=='ok' and r['core']=='rust'"]
ENTRYPOINT ["python", "seed_analytics.py", "--db", "/data/seed.sqlite3"]
CMD ["serve", "--host", "0.0.0.0", "--port", "28467"]
