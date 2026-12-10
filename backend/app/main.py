from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from apscheduler.schedulers.background import BackgroundScheduler
import logging

from app.config import settings
from app.database import engine, Base, SessionLocal
from app.routes import api_router
from app.models.user import User
from app.models.diagnostics import DiagnosticRecord, Alert
from app.core.security import get_password_hash
from app.core.rbac_seed import seed_rbac
from app.services.diagnostic_scheduler import run_diagnostics_job

# Configure basic logging for the app
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Create tables if they don't exist
Base.metadata.create_all(bind=engine)


def create_initial_admin():
    """Seed RBAC roles/permissions and ensure the initial admin user has ADMIN role_id."""
    if settings.SECRET_KEY == "1234":
        logger.warning("SECRET_KEY is using the default insecure value '1234'. Set SECRET_KEY in .env for non-local use.")
    if settings.INITIAL_ADMIN_PASSWORD == "1234":
        logger.warning("INITIAL_ADMIN_PASSWORD is using the default value '1234'. Set INITIAL_ADMIN_PASSWORD in .env.")

    db = SessionLocal()
    try:
        roles = seed_rbac(db)
        admin_role = roles.get("ADMIN")
        admin_email = settings.INITIAL_ADMIN_EMAIL
        admin = db.query(User).filter(User.email == admin_email).first()
        if not admin:
            hashed_password = get_password_hash(settings.INITIAL_ADMIN_PASSWORD)
            new_admin = User(
                name="System Admin",
                email=admin_email,
                password_hash=hashed_password,
                role="ADMIN",
                role_id=admin_role.id if admin_role else None,
                status="ACTIVE",
            )
            db.add(new_admin)
            db.commit()
            logger.info(f"Initial admin created: {admin_email}")
        else:
            if admin_role and admin.role_id != admin_role.id:
                admin.role_id = admin_role.id
            db.commit()
    finally:
        db.close()

scheduler = BackgroundScheduler()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    create_initial_admin()
    
    # Initialize scheduler exactly once
    scheduler.add_job(
        run_diagnostics_job,
        'cron',
        minute='*/5',
        id='diagnostics_5m_job',
        replace_existing=True
    )
    scheduler.start()
    logger.info("APScheduler started with diagnostic job every 5 minutes.")
    
    yield
    
    # Shutdown
    scheduler.shutdown()
    logger.info("APScheduler shut down.")

app = FastAPI(
    title="PanelIQ API",
    description="IoT-based solar panel performance and fault monitoring platform",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# CORS middleware
cors_origins = [origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins or ["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")

@app.get("/api/v1/health")
def health_check():
    return {"status": "ok"}
