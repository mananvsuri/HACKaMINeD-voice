# Deploying HACKaMINeD

Two supported shapes. Pick one.

| | Option A: single service | Option B: split |
|---|---|---|
| What runs | FastAPI serves the API **and** the built React bundle | Static CDN frontend + separate API service |
| Config needed | `GROQ_API_KEY` only | `GROQ_API_KEY`, `VITE_API_URL`, `ALLOWED_ORIGINS` |
| CORS | not involved (same origin) | must be configured |
| Best for | demos, hackathon judging, fastest path | production, CDN-served frontend |

Option A is the default and what `render.yaml` describes.

---

## Before you start

Get a Groq API key from <https://console.groq.com/keys>. Nothing AI-related works
without it: voice ordering, the conversational call agent, and the WhatsApp
campaign generator all call Groq.

The rest of the app (dashboard, margin analysis, combo suggestions, order
history) works without a key. Those endpoints return HTTP 503 with an
explanatory message rather than crashing the server.

---

## Option A: single service

The root `Dockerfile` builds the frontend with `VITE_API_URL=/api`, copies the
bundle into the backend image, and FastAPI serves it with a SPA fallback so
`/orders`, `/voice`, and `/call` survive a hard refresh.

### Render (uses the committed blueprint)

1. Push this branch to GitHub.
2. Render Dashboard → **New** → **Blueprint** → select the repo.
3. Render reads `render.yaml` and prompts for `GROQ_API_KEY`. Paste it.
4. Apply. First build takes a few minutes.

Your app is at `https://<service-name>.onrender.com`. Check
`https://<service-name>.onrender.com/health` — it reports whether the key was
picked up and whether the frontend bundle is being served.

### Railway

New Project → Deploy from GitHub repo. Railway detects the root `Dockerfile`.
Add `GROQ_API_KEY` under Variables, then generate a domain under Settings →
Networking.

### Fly.io

```bash
fly launch --dockerfile Dockerfile   # accept the generated fly.toml
fly secrets set GROQ_API_KEY=your_key_here
fly deploy
```

### Google Cloud Run

```bash
gcloud run deploy hackamined --source . \
  --set-env-vars GROQ_API_KEY=your_key_here \
  --allow-unauthenticated --region asia-south1
```

### Locally, exactly as deployed

```bash
docker build -t hackamined .
docker run -p 8000:8000 -e GROQ_API_KEY=your_key_here hackamined
# open http://localhost:8000
```

---

## Option B: split frontend and backend

### Backend

Deploy `backend/Dockerfile` (or a plain Python service with build
`pip install -r requirements.txt` and start
`uvicorn main:app --host 0.0.0.0 --port $PORT`, root directory `backend`).

Set:

- `GROQ_API_KEY` — your key
- `ALLOWED_ORIGINS` — your frontend origin, e.g. `https://your-app.vercel.app`

Leave `ALLOWED_ORIGINS` unset only if you are fine with the API accepting
requests from any origin.

### Frontend on Vercel

1. Import the repo, set **Root Directory** to `frontend`.
2. Add environment variable `VITE_API_URL` = `https://your-backend.onrender.com/api`.
3. Deploy. `frontend/vercel.json` already handles the SPA rewrite.

### Frontend on Netlify

Base directory `frontend`, build `npm run build`, publish `frontend/dist`, and
set the same `VITE_API_URL`. `frontend/public/_redirects` handles the rewrite.

### Frontend as a Render static site

```yaml
services:
  - type: web
    runtime: static
    name: hackamined-web
    buildCommand: cd frontend && npm ci && npm run build
    staticPublishPath: frontend/dist
    routes:
      - type: rewrite
        source: /*
        destination: /index.html
    envVars:
      - key: VITE_API_URL
        value: https://hackamined-api.onrender.com/api
```

### The two things that break split deploys

**`VITE_API_URL` must end in `/api`.** `src/api/api.js` appends paths like
`/revenue/insights` to it. Without the suffix every request 404s.

**`VITE_API_URL` is baked in at build time, not read at runtime.** Vite inlines
it during `npm run build`. Changing it in your host's dashboard does nothing
until you trigger a fresh build.

---

## Environment variables

| Variable | Where | Required | Purpose |
|---|---|---|---|
| `GROQ_API_KEY` | backend | for AI features | Whisper transcription and chat model calls |
| `GROQ_MODEL` | backend | no | Chat model. Defaults to `openai/gpt-oss-120b` |
| `GROQ_TRANSCRIBE_MODEL` | backend | no | Defaults to `whisper-large-v3` |
| `VITE_API_URL` | frontend build | Option B only | API base URL, must include `/api` |
| `ALLOWED_ORIGINS` | backend | Option B only | Comma-separated CORS origins. Default `*` |
| `DATABASE_URL` | backend | no | Postgres URL. Defaults to SQLite |
| `DATA_DIR` | backend | no | Directory for the SQLite file |
| `AUTO_SEED` | backend | no | `false` disables demo seeding on boot |
| `PORT` | backend | no | Injected by most hosts. Defaults to 8000 |

Templates: `backend/.env.example`, `frontend/.env.example`.

---

## Things worth knowing before you demo

**The API has no authentication.** Every endpoint is public, and the voice and
marketing endpoints spend your Groq quota on each call. Anyone who finds the URL
can drain it. For a time-boxed demo that is usually an accepted trade-off, but
don't leave it running indefinitely on a key you care about. If you need to
lock it down, an API-key header check in FastAPI plus a matching header from the
frontend is the smallest useful step.

**Data resets on redeploy.** The default SQLite database lives on the container
filesystem, which most platforms discard on restart. Demo data is regenerated
automatically at startup, so the dashboard is never empty, but orders placed
during a demo disappear on the next deploy. To keep them, provision Postgres and
set `DATABASE_URL`; `psycopg2-binary` is already in `requirements.txt`. On Render
the free tier has no persistent disk, so Postgres is the only durable option
there.

**Microphone access requires HTTPS.** Browsers only expose `getUserMedia` on
secure origins. All the hosts above serve HTTPS by default, so this only bites
you if you expose a raw HTTP address.

**Free tiers sleep.** Render's free web services spin down when idle; the first
request after that takes 30–60 seconds. Worth waking the app up before a live
demo.

---

## Verifying a deploy

```bash
curl https://your-app.example.com/health
# {"status":"ok","groq_key_configured":true,"serving_frontend":true}

curl https://your-app.example.com/api/revenue/insights   # should return JSON
```

If `groq_key_configured` is `false`, the key did not reach the process. If
`serving_frontend` is `false` on an Option A deploy, the frontend build stage
did not produce a bundle — check the build logs.
