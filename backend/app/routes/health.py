from fastapi import APIRouter
from datetime import datetime, timezone
from app.config import settings
from app.database import db_manager

router = APIRouter()

@router.get("/health")
def health_check():
    db_status = db_manager.get_status()
    return {
        "status": "ok",
        "service": "DIRELY",
        "tagline": settings.TAGLINE,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": db_status
    }
