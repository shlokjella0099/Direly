import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import db_manager
from app.routes import health, runs, versions, compare, findings, replay, demo

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("direly.main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Connect to MongoDB and initialize indexes
    logger.info("Initializing DIRELY backend services...")
    db_manager.connect()
    yield
    # Shutdown
    if db_manager.client:
        logger.info("Closing MongoDB connections...")
        db_manager.client.close()

app = FastAPI(
    title=settings.PROJECT_NAME,
    description=settings.TAGLINE,
    version=settings.VERSION,
    lifespan=lifespan
)

# CORS configuration for React frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS if settings.CORS_ORIGINS else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(health.router, tags=["Health"])
app.include_router(runs.router, prefix="/api", tags=["Runs & Ingestion"])
app.include_router(versions.router, prefix="/api", tags=["Versions"])
app.include_router(compare.router, prefix="/api", tags=["Regression Comparison"])
app.include_router(findings.router, prefix="/api", tags=["Diagnostic Findings"])
app.include_router(replay.router, prefix="/api", tags=["Replay & Fix Verification"])
app.include_router(demo.router, prefix="/api", tags=["Demo"])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=True)
