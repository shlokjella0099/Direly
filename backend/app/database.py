import logging
from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
import mongomock
from app.config import settings

logger = logging.getLogger("direly.database")

class Database:
    client: MongoClient = None
    db = None
    is_mock: bool = False
    connected: bool = False

    def connect(self):
        """Establishes connection to MongoDB Atlas or local MongoDB instance, with graceful fallback to mongomock if unavailable."""
        uri = settings.MONGODB_URI
        try:
            logger.info(f"Connecting to MongoDB with URI: {uri[:15]}...")
            self.client = MongoClient(
                uri,
                serverSelectionTimeoutMS=4000,
                connectTimeoutMS=4000,
                socketTimeoutMS=4000
            )
            # Test connection with ping command
            self.client.admin.command('ping')
            self.db = self.client[settings.DB_NAME]
            self.is_mock = False
            self.connected = True
            logger.info("Successfully connected to live MongoDB!")
        except (ConnectionFailure, ServerSelectionTimeoutError, Exception) as e:
            logger.warning(f"Could not connect to live MongoDB ({e}). Falling back to in-memory MongoDB mock for seamless development/testing.")
            self.client = mongomock.MongoClient()
            self.db = self.client[settings.DB_NAME]
            self.is_mock = True
            self.connected = True

        self.init_indexes()

    def init_indexes(self):
        """Initializes collections and required indexes as specified by DIRELY requirements."""
        try:
            # 1. events collection: UNIQUE index on eventId, plus query indexes
            self.db.events.create_index([("eventId", ASCENDING)], unique=True)
            self.db.events.create_index([("runId", ASCENDING)])
            self.db.events.create_index([("versionId", ASCENDING)])
            self.db.events.create_index([("testCaseId", ASCENDING)])
            self.db.events.create_index([("type", ASCENDING)])
            self.db.events.create_index([("status", ASCENDING)])
            self.db.events.create_index([("timestamp", DESCENDING)])

            # 2. runs collection: UNIQUE index on runId, plus query indexes
            self.db.runs.create_index([("runId", ASCENDING)], unique=True)
            self.db.runs.create_index([("versionId", ASCENDING)])
            self.db.runs.create_index([("projectId", ASCENDING)])
            self.db.runs.create_index([("status", ASCENDING)])
            self.db.runs.create_index([("startedAt", DESCENDING)])

            # 3. versions collection: UNIQUE index on versionId, plus query indexes
            self.db.versions.create_index([("versionId", ASCENDING)], unique=True)
            self.db.versions.create_index([("projectId", ASCENDING)])
            self.db.versions.create_index([("createdAt", DESCENDING)])

            # 4. findings collection
            self.db.findings.create_index([("versionId", ASCENDING), ("baseVersionId", ASCENDING)])
            self.db.findings.create_index([("createdAt", DESCENDING)])

            # 5. projects collection
            self.db.projects.create_index([("projectId", ASCENDING)], unique=True)

            logger.info("MongoDB collections and indexes initialized successfully.")
        except Exception as e:
            logger.error(f"Error initializing indexes: {e}")

    def get_status(self):
        return {
            "status": "connected" if self.connected else "disconnected",
            "is_mock": self.is_mock,
            "mode": "in-memory-mock" if self.is_mock else "mongodb-atlas/direct",
            "database_name": settings.DB_NAME,
            "collections": ["projects", "versions", "runs", "events", "findings"]
        }

db_manager = Database()

def get_db():
    if not db_manager.connected or db_manager.db is None:
        db_manager.connect()
    return db_manager.db
