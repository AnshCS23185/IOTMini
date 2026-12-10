import logging
import asyncio
import inspect
import threading
import redis
from app.config import settings
from app.database import SessionLocal
from app.models.panel import Panel
from app.services.diagnostic_service import DiagnosticService

logger = logging.getLogger(__name__)

_local_lock = threading.Lock()

# Basic Redis connection (optional; falls back to in-process lock if unavailable)
try:
    redis_client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1)
except Exception as e:
    logger.warning(f"Failed to initialize Redis client ({e}); scheduler will use local lock.")
    redis_client = None


def _acquire_lock():
    """Try Redis distributed lock first; fall back to local threading lock if Redis is unreachable."""
    if redis_client is not None:
        try:
            lock = redis_client.lock("diagnostic_scheduler_lock", timeout=240, blocking_timeout=1)
            if lock.acquire():
                return ("redis", lock)
            return ("busy", None)
        except Exception as e:
            logger.warning(f"Redis lock unavailable ({e}); falling back to local lock.")

    if _local_lock.acquire(blocking=False):
        return ("local", _local_lock)
    return ("busy", None)


def _release_lock(lock_kind, lock_obj):
    if lock_kind == "redis" and lock_obj is not None:
        try:
            lock_obj.release()
        except Exception:
            pass
    elif lock_kind == "local" and lock_obj is not None:
        try:
            lock_obj.release()
        except Exception:
            pass


async def _evaluate_panels_async(active_panels, db):
    success_count = 0
    failed_count = 0
    for panel in active_panels:
        logger.info(f"Evaluating diagnostics for panel {panel.id}")
        try:
            res = DiagnosticService.evaluate_panel(panel, db)
            if inspect.isawaitable(res):
                res = await res
            logger.info(f"Panel {panel.id} -> {res.status}")
            success_count += 1
        except Exception as e:
            failed_count += 1
            logger.error(f"Diagnostic evaluation failed for panel {panel.id}: {e}")
            db.rollback()
    return success_count, failed_count


def run_diagnostics_job():
    logger.info("DIAGNOSTICS JOB STARTED")

    lock_kind, lock_obj = _acquire_lock()
    if lock_kind == "busy":
        logger.info("Another worker is already running the diagnostics job. Skipping.")
        return

    db = SessionLocal()
    try:
        active_panels = db.query(Panel).filter(Panel.status == "ACTIVE").all()
        total_panels = len(active_panels)
        logger.info(f"Active panels found: {total_panels}")

        success_count, failed_count = asyncio.run(_evaluate_panels_async(active_panels, db))

        logger.info(
            f"DIAGNOSTICS JOB COMPLETED\n"
            f"Panels evaluated: {total_panels}\n"
            f"Successful: {success_count}\n"
            f"Failed: {failed_count}"
        )
    except Exception as e:
        logger.error(f"Error in diagnostics job: {e}")
    finally:
        db.close()
        _release_lock(lock_kind, lock_obj)
