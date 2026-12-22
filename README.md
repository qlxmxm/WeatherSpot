# Weather Spot

Local weather-aware place recommendation prototype.

## Stack
- React + Vite, Axios, TanStack React Query
- FastAPI, Pydantic, SQLAlchemy, JWT bearer authentication
- PostgreSQL via Docker Compose
- Argon2 password hashing with `pwdlib`
- LangChain retrieval with a local persistent Chroma vector store
- Open-Meteo weather API (15-minute cache and UI refresh cadence; response labels sample data and marks the last successful observation stale if refresh fails)
- OpenStreetMap/Nominatim place coordinates cached in PostgreSQL

## Run locally with Docker Compose
1. Copy `.env.example` to `.env` and replace `JWT_SECRET` with a random secret of at least 32 characters. Watsonx stays disabled unless you explicitly enable it.
2. Start the complete stack from the project root: `docker compose up -d --build`.
3. Open `http://localhost:5173`. The API docs are at `http://localhost:8000/docs`.

Docker Compose builds the React/Nginx frontend and FastAPI backend, starts PostgreSQL, applies Alembic migrations before the API starts, and keeps PostgreSQL and Chroma data in named volumes.
The place detail dialog uses React Leaflet and OpenStreetMap raster tiles, with visible attribution. FastAPI proxies tiles with a Weather Spot User-Agent and caches up to 1,024 tiles for seven days. The endpoint is configurable through `VITE_OSM_TILE_URL`; follow the [OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/).

Ports are bound to `127.0.0.1` (this PC only). To open the web UI to your LAN or Tailscale, set `WEB_BIND=0.0.0.0` in `.env`; the database and API ports stay local.

## Production
- `compose.prod.yaml`: only Nginx (80/443) is published; DB and API stay on the internal network, `/docs` is disabled, logs rotate.
- `deploy/init-letsencrypt.sh` issues the first HTTPS certificate (`--self-signed` for local checks, `STAGING=1` for practice); certbot renews automatically.
- `deploy/backup-db.sh` dumps PostgreSQL to `backups/` and keeps the latest 14.
- Step-by-step server guide: `deploy/DEPLOY.md`. Secrets template: `.env.prod.example`. CI draft: `work/ci.yml` (copy to `.github/workflows/ci.yml`).
- Health: `GET /api/health` (process) and `GET /api/ready` (database).

## Run in development mode
1. Start Docker Desktop, then run `docker compose up -d db` from the project root.
2. In `backend`, activate `..\.venv\Scripts\Activate.ps1`, run `alembic upgrade head`, then run `python -m uvicorn app.main:app --reload`.
3. In `frontend`, run `npm run dev`.

## Database migrations
Alembic tracks schema changes in `backend/alembic/versions`. Docker applies migrations before starting FastAPI. For local development, run `alembic upgrade head` from `backend` before starting the API.

## Place data
The project starts with six seed places and includes a one-time Nominatim importer for their OpenStreetMap coordinates plus eight additional curated Seoul places. The app stores OSM IDs and coordinates in PostgreSQL; normal browsing does not query Nominatim.

- Development mode, from `backend`: `python scripts/import_osm_places.py` and `python scripts/import_osm_pois.py`
- Docker Compose: `docker compose exec backend python scripts/import_osm_places.py` and `docker compose exec backend python scripts/import_osm_pois.py`

The importers skip cached records and wait 1.1 seconds between Nominatim requests. This is a one-time import; the app does not use Nominatim as a live search API. Coordinates and OSM IDs come from OSM; Weather Spot provides the short descriptions and theme labels. Follow the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/), including its request limit and attribution requirements.

## API
- `GET /api/health`, `GET /api/map-tiles/{z}/{x}/{y}.png`
- `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- `GET /api/locations`, `GET /api/places`, `GET /api/places/{place_id}`
- `GET /api/recommendations?theme=walk&location=city-hall&radius_km=15` (each result includes weather, theme, and distance reasons for its score)
- Authenticated: `GET /api/me/favorites`, `PUT` and `DELETE /api/me/favorites/{place_id}`

JWT tokens expire after 60 minutes. Favorites belong to the signed-in PostgreSQL user. The place detail guide retrieves relevant local notes from `backend/app/knowledge/visit_guides.json` through LangChain and Chroma. On first retrieval after an API start, the Chroma collection adds new notes, refreshes changed notes by content hash, and removes stale notes. Chroma may download its default local embedding model the first time it indexes a query; this does not use a paid API. Watsonx.ai generation is disabled by default. Enabling it sends the place and weather context to IBM; check IBM account pricing before setting `WATSONX_ENABLED=true` and adding credentials. AWS deployment remains future work.


## Weather preference profiles and chat
People like different weather, so besides the sunset rules there is a shared profile engine (`backend/app/profiles.py`): fog, clear sky, rainy day, snowy day, stargazing, sunrise, cloudscape, and a mild walk. Each profile lists ideal ranges (cloud cover, visibility, dew-point gap, moon brightness, precipitation, …) and scores the forecast as a grade plus short reasons. Place attributes that are not verified (light pollution, view, quiet) are never scored; they are shown as notes.

`POST /api/chat` takes a sentence such as "별이 보고 싶은 밤이야, 홍대에서 차로 1시간", shows what it understood (defaults are marked), and returns up to three places. If nothing fits it says why with forecast data and suggests a better day. Rules parse the sentence for free; watsonx is only a fallback to classify the theme and shares the daily call limit. `GET /api/profiles` lists the presets.

## Current MVP scope
- The interface follows the selected Seoul area and shows live weather in both the overview and hero panel. Weather and recommendation queries refresh every 15 minutes; request failures expose a retry action.
- Recommendation scores explain rain, wind, temperature, selected theme, and distance factors. The current curated dataset covers 14 Seoul places; the importer is a one-time data bootstrap, not continuous nationwide place discovery.
- Account registration, sign-in, and per-user saved places work in the local stack. Expired favorite requests return the UI to the signed-out state.
- Watsonx.ai is an optional integration and remains disabled. AWS resources have not been created. Both require separate credentials or deployment choices; AWS services can incur charges.

Before a public or commercial release, decide on a larger maintained place dataset, production authentication and secret handling, hosting and domain, privacy/retention policy, and an OSM tile provider appropriate for expected traffic. This prototype does not include password recovery, email verification, or multi-region place coverage.


26 places have a photo, shown on the card and detail view with the source file, creator, and license link (the remaining places use an illustration). Photographs are hot-linked from Wikimedia Commons (including material from the Korea Tourism Organization under KOGL Type 1) under the listed open licenses; they are not stored in this repository. A place illustration remains as an automatic fallback if a remote image cannot load. See [NOTICE.md](NOTICE.md) for all third-party data and credits.


## Enable IBM watsonx.ai generation
The LangChain `ChatWatsonx` integration is already in `backend/app/rag.py`. It is gated by `WATSONX_ENABLED` and falls back to local Chroma RAG guidance when credentials are absent or the integration is disabled.

1. In IBM Cloud, create an API key under **Manage > Access (IAM) > API keys**. IBM shows the secret only once; keep it private and do not paste it into chat or commit it.
2. Put the API key in the `WATSONX_API_KEY` line in the ignored local `.env` file. The local `.env` is prefilled with the Dallas endpoint and the project ID shown in the user's Watsonx project screenshot.
3. Set `WATSONX_ENABLED=true` in `.env`. The default model is `ibm/granite-3-3-8b-instruct`; change it if the model is unavailable in the selected project/region.
4. From the project root, run `docker compose up -d backend` to recreate FastAPI with the new environment.
5. Open a place detail. `Watsonx.ai · RAG` indicates successful LLM generation; `Local knowledge · RAG` means the local fallback was used.

Keep the account on the free Lite plan and check its token quota in IBM Cloud. Do not upgrade to a billable plan for this setup. The IBM API key is stored only in the ignored local `.env` file.
