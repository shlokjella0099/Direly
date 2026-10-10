import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from backend root or current dir
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

class Settings:
    PROJECT_NAME: str = "DIRELY"
    TAGLINE: str = "Detect the regression. Diagnose the likely cause. Verify the fix."
    VERSION: str = "1.0.0"
    
    # MongoDB Atlas or Local URI
    MONGODB_URI: str = os.getenv("MONGODB_URI", "mongodb://localhost:27017/direly")
    DB_NAME: str = os.getenv("DB_NAME", "direly")
    
    PORT: int = int(os.getenv("PORT", "8000"))
    HOST: str = os.getenv("HOST", "0.0.0.0")
    
    CORS_ORIGINS: list[str] = [
        origin.strip() 
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173").split(",")
        if origin.strip()
    ]
    
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")

settings = Settings()
