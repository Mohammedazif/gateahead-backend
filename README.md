# GateAhead API

India-wide railway level-crossing alerts. This repository is the Python service: FastAPI and the Telegram bot. The website and the phone app are separate repositories.

Crossings and trains are fetched from the user's location. There is no hardcoded station, train, or gate catalog.

## What users do

1. `/setlocation` — Telegram GPS (where they are).
2. `/nearby` — OpenStreetMap crossings around them.
3. `/predict` — trains on that stretch (erail train list + RailYatri live status).
4. `/subscribe` — ping when a nearby cluster is about to close.
5. `/markgate` — submit a missing crossing for review. Pending pins remain private.
6. `/clearlocation` — erase the saved Telegram location and stop alerts.

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # set TELEGRAM_BOT_TOKEN
pytest
python -m gateahead.bot
```

HTTP API (same engine):

```bash
uvicorn gateahead.api.app:app --host 0.0.0.0 --port 8000
```

The website calls this API under `/api`.

The API uses the peer address resolved by Uvicorn for rate limiting. If it runs
behind a reverse proxy, set `FORWARDED_ALLOW_IPS` to the actual trusted proxy
addresses or networks in that deployment.

## Shared snapshots and community reports

Live train responses are cached for 90 seconds in SQLite, preserving their fetch time so report age continues increasing between checks. API and bot processes using the same database share snapshots and fetch leases, including concurrent checks. Separate hosts need a shared storage design before they can share this cache. The cache reduces provider traffic; it does not improve source freshness or establish an upstream request allowance.

`GET /predict` includes `generated_at`, `refresh_after_seconds`, and `gate_predictions`. Each gate prediction has its own `id`, train, ETA, barrier lead time, status, basis, and report age. Grouped approaching rows list only gates still ahead; clients must not apply a cluster's minimum ETA to every gate. Approaching trains include `basis` and `age_min`; scene trains also include their estimation basis and `position_on_segment`. That flag is false when a distant position would otherwise be clamped to the end of the short displayed track. Clients use it to avoid placing a faraway train beside the gate. Scene trains include `snapshot_at` (Unix seconds) and optional `motion` (`direction` on the rail, `speed_kmh`, `valid_for_sec`). For a closed crossing, the drawn track expands to include the estimated approaching position. The motion validity window ends when the source report reaches eight minutes old. Clients use the crossing ETA to estimate movement in real time, bounded by that validity window; they must not replay a fixed-duration crossing when a scene opens. Stopped trains, reports at least eight minutes old, uncertain timings, and unknown travel directions omit `motion`. Later timetable estimates remain available in crossing details. Clients keep prediction labels separate from actual barrier observations.

Rail fragments use the closest forward connection and reject turnbacks or lateral jumps onto neighbouring parallel tracks. A train keeps its identity and travel direction across crossing views. Track placement is estimated because the source does not supply confirmed occupied-track assignments.

Web clients can add `progressive=true` to `GET /predict` to start a check and receive its ID immediately. Poll `GET /predict/checks/{check_id}?after={revision}` for newer results until `done` is true. Interim results have partial coverage and can show live reports before a crossing estimate is available. Each result replaces the preceding revision. Clients that omit the flag receive the existing single prediction response.

Train discovery combines station-pair searches with at most three departure boards: a local station and regional anchors on either side of the area, preferring junctions and central stations. The regional catalog is searched within 150 km without expanding the crossing map or adding Overpass requests. A geographic alignment check keeps the fallback board near the regional axis rather than selecting a distant inland branch. These lookups are cached for ten minutes. Every geographically matching indexed route can supplement provider discovery, including expresses skipping local stations. The old 30-candidate, five-fallback, and 200-route cutoffs have been removed. An SQLite R-tree indexes the legs between located timetable points; existing routes are indexed during migration without changing their freshness. The coarse lookup is padded by 25 km for bends and is followed by passage and crossing placement checks. This index describes timetable legs, not confirmed occupied tracks or a complete national railway graph.

`LIVE_CHECK_BUDGET` (default 30) bounds uncached live train checks per request. Fresh shared snapshots add no provider calls. Pending candidates rotate using their last check time, with scheduled passage proximity breaking ties. Both `/predict` and `/scene` return `coverage`, including `candidates`, `live_candidates`, `live_checked`, `live_reports`, `unavailable_live`, `unavailable_discovery`, `pending_live`, `missing_or_stale_routes`, and `limited`. `unavailable_discovery` counts failed or unreadable station-board/pair lookups for that request; successfully indexed routes and other discoveries remain available. A provider's identifiable delimiter-only empty pair response remains a valid empty result, while unreadable pages do not establish an empty line or become cached empty boards. The clients show incomplete checks instead of treating a limited result as an empty line. `checked` counts live lookups, including fresh cached lookups. Coverage state belongs to the request and is not shared between simultaneous locations. Timetable eligibility retains the existing live window (six hours behind to 150 minutes ahead) and the eight-hour schedule display window. Unknown extreme delays and multiple simultaneous runs remain upstream/operating-date limitations.

Malformed map responses and nonfinite map geometry fail over to the next map provider instead of becoming a successful empty map. A valid empty map remains valid. Expected network, timeout, or decoding failures in a train lookup do not discard healthy services from the same request; failed timetable retrievals retain their refresh backoff. Request cancellation still propagates, and a canceled caller cannot cancel another caller's shared live fetch.

Map mirrors share a 75-second lookup budget. Train requests give map, discovery, live reports and timetable refresh an 84-second combined window. Completed lookups remain available when another lookup runs out of time. A cached map can be reused for up to 24 hours when all mirrors fail. Retained data includes `map_warning`, with `map_age_seconds` when the last map fetch time is available. Prediction `coverage.status` describes completeness for this check and remains separate from nationwide coverage.

Routes older than `ROUTE_MAX_AGE_HOURS` (default 168) remain discovery hints but cannot provide timetable estimates until refreshed. Failed refreshes retain their previous data and back off. Gate ETAs use route position, direction, report age, and timetable interpolation; the gate's nearest station need not be a scheduled stop. A current moving report takes precedence over schedule eligibility. Operating weekdays refer to the origin departure date, including journeys lasting three or more days. Closure remains an estimate based on the configured lead time, not a barrier observation.

Railway scheduling, discovery priority, live-position timestamps, and generated prediction times explicitly use Indian Standard Time (UTC+05:30), independent of the server's `TZ` setting. Scene snapshot timestamps remain absolute Unix seconds. Deploying on a UTC host therefore does not shift an Indian timetable by five and a half hours or change the origin operating weekday after Indian midnight. Explicit naive datetimes supplied to domain helpers still represent Indian timetable wall time; ordinary API callers do not supply those clocks.

For long nonstop timetable legs whose junctions lie outside the local map, a bend can support an estimated crossing position when the mapped rail continues through the gate in the leg's direction and the trip via the gate fits the published distance. This fallback stays within eight kilometres of the timetable chord and preserves the route bracket. A reported train on a separate mapped rail component excludes that crossing. Other inferred bend estimates retain uncertain timing: they cannot assert closure or animate a crossing, because route geometry alone does not identify the occupied line.

Crossing scenes retain every identified service and expand the view for all trains in the estimated closure window. A scene train may include `track` with `estimated: true`, its own `rail`, `along_km`, `position_on_segment`, and `motion`. That path comes from the nearby connected rail only when it reaches the crossing corridor. The original top-level geometry and per-train fields remain available to existing clients. These projections add no provider requests.

Train names from existing discovery and live payloads are retained in SQLite and applied to timetable-only positions, without additional provider requests. A live name takes precedence; when no official name is available, the route endpoints provide a description instead.

`GET /reports?crossing_id=...` returns recent, unverified community observations. `POST /reports` accepts `crossing_id`, `installation_id`, `state` (`open`, `closed`, or `wrong_location`), `lat`, and `lon`. Submissions are checked against the mapped crossing, replace that installation's previous observation for the same gate, and expire after ten minutes. Installation identifiers are hashed and excluded from responses. Reports do not alter predictions or train alerts.

Public user pins have opaque IDs. Existing links to previously public pins
resolve to their replacements through `/scene` and `/reports`. Scene responses
set `legacy_alias_resolved` when a legacy request resolves to an opaque ID.

Predictions and scenes retain their shared limit of 20 requests per IP per ten minutes and now return `Retry-After` when limited. Report submissions have a separate limit of ten per IP per ten minutes. Listing reports does not fetch train data.

## Saved-gate phone alerts

Phone alerts run with the API when `GATEAHEAD_FCM_PROJECT_ID` and Google Application Default Credentials are available. On a server with a service account file, mount the file outside the app directory and set `GOOGLE_APPLICATION_CREDENTIALS` to its absolute path. The account needs permission to send FCM messages in the configured project. Use the same Firebase project in the phone build. [Firebase HTTP v1 setup](https://firebase.google.com/docs/cloud-messaging/send/v1-api)

`GET /phone-alerts` reports `disabled`, `starting`, `ready`, or `degraded` delivery status. It also reports area scan failures and provider backoff. `POST /phone-alerts/status` returns the installation's current revision, subscription count, and whether its supplied Firebase installation ID is verified. For a new or changed Firebase installation ID, call `POST /phone-alerts/challenge` with the installation's device key, Firebase installation ID, and next revision. The response includes a challenge ID. The challenge secret arrives as a silent Firebase message while the app is open. Use both values to complete enrollment within two minutes. Installation proof expires after 45 days.

`POST /phone-alerts` replaces the complete subscription list at the supplied revision. Revisions increase with each change. An empty list revokes the installation even if delivery is disabled. Enrollment accepts up to five mapped crossings. Each gate has a 5, 10 or 15 minute warning window and an Indian Standard Time schedule. Overnight weekday schedules use the weekday on which the window starts. Enrollment can return a capacity error when the worker's area, phone, or subscription limit is full.

The worker scans all admitted areas with an active subscription in each poll. Messages use fresh observed predictions. Queued delivery expires by the estimated closure, observation expiry, or end of subscribed hours, whichever comes first. Dated train runs are deduplicated per installation and crossing for seven days. Undated observations use a two-hour duplicate window. Android phone builds display data messages locally. iOS uses an APNs alert with a crossing and train run collapse ID so retries reuse the same notification identifier. When an iOS device is offline, APNs keeps one waiting notification per app. An already displayed iOS alert can stay in Notification Center. Its tap opens the crossing for an updated check. SQLite maintains bounded delivery claims, provider backoff, and installation expiry even when the worker is disabled. [APNs delivery behavior](https://developer.apple.com/documentation/usernotifications/sending-notification-requests-to-apns)

`GATEAHEAD_PHONE_ALERT_POLL_SECONDS` defaults to 120 (60–180 seconds). `GATEAHEAD_PHONE_ALERT_AREAS_PER_POLL` defaults to 6 (1–12), `GATEAHEAD_PHONE_ALERT_SCAN_SECONDS` defaults to 45 (10–80 seconds and at least 15 seconds shorter than the poll interval), and `GATEAHEAD_PHONE_ALERT_MAX_PHONES` defaults to 60 (1–120). `GATEAHEAD_PHONE_ALERT_MAX_SUBSCRIPTIONS` defaults to up to 60 and is capped according to the configured scan and poll times. Invalid values disable phone alert delivery and appear in the API log. If lowering these limits or consolidating databases leaves more subscriptions than the worker can serve, delivery is degraded until the workload fits. Check the train providers' allowances before increasing capacity.

## Refreshable train catalog

Run the catalog worker alongside the API or bot, using the same `GATEAHEAD_DATA` directory. It expands the known train list through station boards and fetches current timetable pages independently of user searches. It scans every station/halt in the installed catalog over successive bounded batches. It does not import historical train schedules or require a new API key. Initial bootstrap may take many batches; a successful batch is not proof of nationwide coverage.

```bash
python -m gateahead.catalog status
python -m gateahead.catalog sync --station-limit 25 --route-limit 100
python -m gateahead.catalog sync --watch --interval-seconds 60
python -m gateahead.catalog audit --output /tmp/gateahead-station-coverage.csv
```

The worker refreshes timetables older than 24 hours and boards older than seven days. `--route-refresh-hours`, `--station-refresh-hours`, and batch limits control this work; zero refresh hours forces a recheck of eligible entries. Requests are serial and spaced at least two seconds apart by default. Adjust volume to the provider allowance; pacing does not establish permission or an allowance. Empty boards and malformed/empty timetables count as failures, retain old data, and receive exponential backoff from five minutes up to six hours. Three consecutive failures stop that phase of the batch. Progress, backoff, and a renewable worker lease live in SQLite so restarts resume and concurrent workers do not duplicate a batch. Separate hosts require shared storage or a single designated worker.

Use `--trains /path/train-numbers.txt` to seed five-digit numbers, or `--stations /path/stations.json` to import a station GeoJSON/JSON catalog with the existing station parser. Without an installed station catalog, sync attempts the existing station bootstrap. Station coordinates are resolved into timetables before indexing. A newer station source can therefore expand discovery without code changes.

`GET /coverage` reads only the database. It reports known trains, fresh/stale/missing routes, routes due for daily refresh, failed refreshes, scan counts, route geometry gaps, and oldest/newest successful route check times. Check times describe provider retrieval, not a verified timetable edition. The CSV audit includes every installed station and its route/board coverage; route counts are based on explicit timetable points and do not count inferred passage between distant stops. Neither output independently verifies the completeness of the upstream service list, OSM crossings, freight coverage, diversions, or physical barriers. `national_coverage_verified` remains false.

## Persistent services and refresh monitoring

All entry points resolve `.env` and a relative `GATEAHEAD_DATA` against this backend project, independent of the launch directory. The default is `backend/data/gateahead.db`. For production, set an absolute path on persistent storage. API, Telegram bot and catalog worker must use the same file on the same host. SQLite WAL and a 30-second writer timeout allow their connections to share users, routes, snapshots, discovery progress and refresh leases. Do not put this SQLite file on a network filesystem or give separate containers separate copies.

`compose.yaml` supplies one named volume mounted into all services. Create `.env` from `.env.example`, then:

```bash
docker compose up -d --build api worker
# Enable this profile only when the Telegram bot is wanted and its token is configured:
docker compose --profile telegram up -d bot
docker compose ps
docker compose logs --tail 50 worker
```

The volume survives container replacement. Back it up before changes; `docker compose down -v` deletes the volume. To import this checkout's existing database before first startup:

```bash
docker compose build
docker compose run --rm -v "$(pwd)/data:/import:ro" worker python -m gateahead.database /import/gateahead.db
```

For previous installs that wrote to `src/gateahead/data/gateahead.db`, consolidate it into the selected persistent database with:

```bash
python -m gateahead.database src/gateahead/data/gateahead.db
```

This takes consistent SQLite backups of both databases under `data/backups/`, imports the newer complete route and newer timestamped user/scan records, keeps destination values for untimestamped conflicts, and rebuilds imported route geometry. It preserves retrieval timestamps and leaves the source in place. Restart existing API, bot and worker processes after changing the selected path, so no process continues writing to the old file.

The import includes crossing-detail flags, phone alert settings and revocations, and completed phone delivery records used for deduplication. Pause alert polling while consolidating a live phone-alert database. Workers create new leases and provider challenges after restart. A deployment's optional `crossing-details.json` catalog resides alongside the database and must be copied separately.

Station discovery now tries eRail and falls back to a RailYatri station table that explicitly identifies the requested code. Board departure times and leading-zero train numbers are preserved. Failed requests, unreadable layouts and wrong station pages remain retryable failures instead of empty successful boards. Previously untouched stations with known route points are tried before repeatedly failing stations. Board candidates still need a usable timetable before route-based predictions can be made.

`GET /health` includes a durable `database_id`, provider health and worker state; compare the ID with `python -m gateahead.catalog status` to detect split stores. `GET /coverage` also reports the last completed batch and the last batch that actually refreshed a board or timetable. Failed or idle batches never advance the successful refresh timestamp. Provider counters retain attempts, successes, consecutive failures, last error and last successful retrieval. A successful fallback does not hide the primary provider's failure.

`python -m gateahead.catalog check` exits nonzero when there has never been a successful refresh, the worker heartbeat is over five minutes old, or no successful refresh has occurred for 36 hours. A partial batch with recent progress remains usable and is reported as `partial`. Compose runs this check for the worker every minute. Keep the worker in watch mode with its default one-minute interval; inspect provider counters and the coverage audit when health is degraded. No successful refresh means the catalog is not considered healthy even if the process is alive.

## Existing Render service

Render disks belong to a single service instance ([disk documentation](https://render.com/docs/disks)). Keep the API and catalog worker in the existing `gateahead-api` service so they can share SQLite. `python -m gateahead.runtime` starts both processes, sets the same absolute data directory for each, honours Render's `PORT`, and stops the instance if a required child exits. The platform can then restart the complete service. SIGTERM stops the children, with a bounded hard-stop for stuck processes.

The Docker image now uses this runtime by default. Native Python services can use `pip install .` as the build command and `python -m gateahead.runtime` as the start command. `python -m gateahead.runtime --check-config` validates storage and lists planned services without starting them or revealing the Telegram token. To run the bot in that same instance, configure `TELEGRAM_BOT_TOKEN` and explicitly set `GATEAHEAD_ENABLE_BOT=true`; leave it false for API and worker only. Stop any separate bot using the same token before enabling this one.

RailYatri returns HTTP 403 to requests from Render's addresses, which stops station boards, timetables and live status. Set `GATEAHEAD_RAILYATRI_PROXY` to an HTTP proxy URL (for example `http://user:pass@host:port`) whose addresses RailYatri accepts; only RailYatri requests use it. Without it the station board falls back to eRail, which lists only trains that halt at the station.

`render.yaml` is a proposed configuration for this separately versioned backend repository. It specifies one service instance, a paid `starter` plan and a 1 GB persistent disk at `/var/lib/gateahead`; review these settings against the existing service before applying. Updating the existing service retains its public URL. Creating a different service can require changing the frontend proxy. Mount the disk and set `GATEAHEAD_DATA` to that mount before launching the runtime. Import an existing database using `python -m gateahead.database /path/to/source.db` on the service when the source is available there. The consolidated local database is not embedded in the Docker image.

After deployment, run these commands from Render's service shell:

```bash
python -m gateahead.runtime --check-config
python -m gateahead.catalog status
# One-shot upstream verification: these explicit targets bypass refresh/backoff.
python -m gateahead.catalog sync --station PAY --train 16650 --station-limit 1 --route-limit 1
python -m gateahead.catalog check
```

The target station must already be in the installed station catalog. A target check uses the normal discovery and timetable parsers, writes successful data and failures to the shared database, and does not change retry policy for unrelated entries. One-shot refreshes exit nonzero when a batch is partial or already leased; watch mode keeps running through normal partial batches and honours backoff. Targeted checks cannot be combined with watch mode.

`GET /health` remains process liveness for Render's `healthCheckPath`. `GET /ready` returns HTTP 503 until the worker has recent successful progress, station data, fresh routes and route geometry; it returns 200 when those checks pass. Use `/ready` for an external data-pipeline monitor, and inspect `/coverage` for gaps. Readiness does not mean nationwide coverage is complete. Keeping liveness separate lets the API serve retained data during provider outages while readiness reports the missing refresh.

## Journey dates and operating exceptions

Train identity is `run_id`, formed from the train number and its origin departure date (`start_date`, ISO date in India time). List, scene, passed and unresolved rows retain both fields. Date-specific shared live caches and alert cooldowns prevent one day's run replacing another. Clients group, focus and reconcile trains by this identity while displaying the real train number and origin date. Legacy undated rows remain readable.

For each geographically matching timetable, live candidates include every scheduled origin date whose passage at the crossing falls between `MAX_DELAY_HOURS` ago and eight hours ahead. The default delay lookback is 48 hours, configurable from 6 to 168. Multi-day routes use the original departure date and operating weekdays. Runs more than 150 minutes ahead may use a timetable estimate until their live-check window. The live budget counts journey instances, and pending checks remain visible in coverage. This bounded lookback does not cover arbitrarily late trains.

A dated provider report must echo the requested origin date. Missing or mismatched dates produce an unavailable report with no normal timetable fallback. A confirmed cancellation removes that journey's prediction; diversions and partial cancellations also suppress normal-route timing until an authoritative changed route is available. `service_updates` carries `number`, `run_id`, `start_date`, `status` and `notice`, separately from approaching trains. Browser, phone and Telegram views show these updates without inventing closure times. A simultaneously running older journey remains eligible. Large delays alone do not cancel or finish a train, and stopped-train delay clocks use that journey's actual origin date.

These changes recognize exceptions supplied by the provider. They cannot discover an unreported cancellation or supply a diverted route that the provider does not expose. Nationwide service coverage remains unverified.

## Gate timing

`/predict` and `/scene` give two numbers for each train at a crossing:

- `eta` / `eta_min`: minutes until the train reaches the crossing.
- `closes_in` / `closes_in_min`: minutes until the barrier comes down. This is `eta` minus `GATE_LEAD_MIN` (default 5). Zero or less predicts that the barrier is down; this is not a physical barrier observation.

A train stays `closed` until 2 minutes after its estimated arrival, because the barrier stays down while it clears the road. After that it moves to the `passed` list for 5 minutes, where `ago` / `ago_min` says how many minutes ago it went over.

A stopped report is held at its reported station; its age is never treated as travel time. Its estimated arrival cannot become earlier than the remaining run from that station. If the report is at least eight minutes old and the crossing is still ahead, `/predict` and `/scene` put the train in `awaiting_update` with its last reported station, age, and affected crossing IDs. It receives no passing or closure countdown and is not moved to `passed` by the timer. Clients show “Position update needed” and label other services as other reported trains. A newer moving report restores an estimate; a reported position beyond the gate can establish estimated passage. Stopped scene/list estimates also stop counting down in the browser and become unresolved at the same eight-minute age limit. Arrivals and departures at intermediate timetable stops use their respective clocks.

Stale moving reports and reports without a known source age can also require a position update. A timetable-only estimate has `observed: false`. Passage is tied to evidence for the individual crossing and follows the same clearance window as approaching trains.

The development-only minute-by-minute simulator lives in [`simulator/`](simulator/README.md). It is excluded from the application package. Running `pytest` from this repository runs both backend and simulator tests. The combined workspace audit and scenario inventory are in [`docs/qa/`](docs/qa/TEST_REPORT.txt); those reports also describe the separately versioned website and Flutter checks.

## Layout

```
src/gateahead/     domain + Telegram + FastAPI
  osm.py           Overpass (crossings, stations, rails)
  verify.py        user pin checks
  erail.py         trains between two station codes
  live.py          RailYatri live position
  catalog.py       resumable station discovery, daily timetable refresh, audits
  store.py         SQLite users, gates, train catalog, spatial route index
docs/IMPLEMENTATION_PLAN.md
```
