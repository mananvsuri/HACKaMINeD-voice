import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from routers import revenue, voice, orders, marketing

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# When the built Vite bundle is present, this app serves the UI and the API from
# a single origin (see the root Dockerfile). Left empty for the split deploy
# where the frontend is hosted separately.
FRONTEND_DIST = os.environ.get("FRONTEND_DIST", os.path.join(BASE_DIR, "static"))
SERVE_FRONTEND = os.path.isfile(os.path.join(FRONTEND_DIST, "index.html"))

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create tables and load demo data before serving traffic.

    Hosts with an ephemeral filesystem recreate the SQLite file on every boot,
    so seeding here keeps a fresh deploy usable without a manual shell step.
    Skip it with AUTO_SEED=false when you manage the database yourself.
    """
    if os.environ.get("AUTO_SEED", "true").lower() in ("1", "true", "yes"):
        try:
            from seed import seed

            if seed():
                logger.info("Database seeded with demo menu and order history.")
            else:
                logger.info("Database already populated, skipping seed.")
        except Exception:
            logger.exception("Startup seeding failed; continuing without demo data.")
    yield


app = FastAPI(title="AI-Powered Revenue & Voice Copilot API", lifespan=lifespan)

# Comma-separated list of allowed frontend origins, e.g.
# ALLOWED_ORIGINS="https://my-app.vercel.app,http://localhost:5173"
# Defaults to "*" so the API stays open for local development and demos.
_origins_env = os.environ.get("ALLOWED_ORIGINS", "*").strip()
allow_origins = ["*"] if _origins_env == "*" else [o.strip() for o in _origins_env.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include Routers
app.include_router(revenue.router)
app.include_router(voice.router)
app.include_router(orders.router)
app.include_router(marketing.router)


@app.get("/health")
def health():
    """Lightweight readiness probe for the hosting platform."""
    return {
        "status": "ok",
        "groq_key_configured": bool(os.environ.get("GROQ_API_KEY")),
        "serving_frontend": SERVE_FRONTEND,
    }


if SERVE_FRONTEND:
    _assets_dir = os.path.join(FRONTEND_DIST, "assets")
    if os.path.isdir(_assets_dir):
        app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")

    _index_file = os.path.join(FRONTEND_DIST, "index.html")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        """Serve the React bundle, falling back to index.html for client routes.

        Registered last so every real API route is matched first. Unknown /api
        paths still 404 rather than silently returning HTML.
        """
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        candidate = os.path.normpath(os.path.join(FRONTEND_DIST, full_path))
        # Guard against path traversal before touching the filesystem.
        if candidate.startswith(FRONTEND_DIST) and os.path.isfile(candidate):
            return FileResponse(candidate)

        return FileResponse(_index_file)

else:

    @app.get("/")
    def root():
        return {"message": "Welcome to the SpicePilot AI API!"}


if __name__ == "__main__":
    import uvicorn

    # Hosting platforms inject the port to bind on via $PORT.
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8000)),
    )
