from fastapi import APIRouter
from demo.seed_demo import seed_demo_data
from app.database import db_manager

router = APIRouter()

@router.post("/demo/reset")
def reset_demo_scenario():
    """
    Resets and re-seeds the exact Hackathon Demo scenario in MongoDB:
    - Version A (100% pass)
    - Version B (30% pass, schema mismatch regression)
    - Version C (fix candidate ready for replay)
    """
    seed_demo_data()
    return {
        "status": "success",
        "message": "Demo scenario reset successfully on MongoDB Atlas.",
        "versions": ["version-a", "version-b", "version-c"]
    }
