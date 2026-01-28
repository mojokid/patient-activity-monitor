"""
FastAPI application for Patient Activity Monitoring System.
"""
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field
from datetime import datetime, date
from typing import Optional
import logging
import os

from server.database import get_db, init_db
from server.aggregator import StepAggregator
from server.alerts import alert_manager
from server.firestore_store import FirestoreStepStore

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

USE_FIRESTORE = os.getenv("USE_FIRESTORE", "").strip() in {"1", "true", "True", "yes", "YES"}
FIRESTORE_PROJECT_ID = os.getenv("FIRESTORE_PROJECT_ID")  # optional; ADC usually provides this on Cloud Run
firestore_store: Optional[FirestoreStepStore] = None

app = FastAPI(
    title="Patient Activity Monitoring System",
    description="API for monitoring step data from hearing aid devices",
    version="1.0.0"
)


# Pydantic models for API requests/responses
class StepUpdateRequest(BaseModel):
    user_id: str = Field(..., description="User identifier")
    steps: int = Field(..., ge=0, description="Number of steps in this update")
    timestamp: Optional[datetime] = Field(default=None, description="Timestamp of the update (defaults to now)")


class UserStatsResponse(BaseModel):
    user_id: str
    current_day_steps: int
    current_date: str
    rolling_average: float
    days_in_average: int
    alert_triggered: bool
    threshold_exceeded: bool


class HistoryResponse(BaseModel):
    user_id: str
    history: list[dict]


@app.on_event("startup")
async def startup_event():
    """Initialize database / Firestore on startup."""
    global firestore_store
    if USE_FIRESTORE:
        firestore_store = FirestoreStepStore(project_id=FIRESTORE_PROJECT_ID)
        logger.info("Firestore store initialized (USE_FIRESTORE=1)")
    else:
        await init_db()
        logger.info("SQLite database initialized")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "patient-activity-monitor"}


@app.post("/api/steps")
async def submit_steps(
    update: StepUpdateRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Submit step count update from a client device.
    
    This endpoint:
    - Stores the raw step update
    - Updates the daily aggregate for the user
    - Checks if alerts should be triggered
    """
    try:
        # Use provided timestamp or current time
        timestamp = update.timestamp or datetime.utcnow()

        current_date = timestamp.date()

        if USE_FIRESTORE:
            if firestore_store is None:
                raise RuntimeError("Firestore store not initialized")

            current_steps = await firestore_store.add_steps(update.user_id, update.steps, timestamp)
            rolling_avg, days_count = await firestore_store.get_rolling_average(update.user_id, current_date)
            alert_triggered = False
            if days_count >= 1:
                alert_triggered = await firestore_store.maybe_create_rolling_avg_alert(
                    update.user_id, current_date, current_steps, rolling_avg
                )

            return {
                "status": "success",
                "user_id": update.user_id,
                "steps_added": update.steps,
                "current_day_total": current_steps,
                "rolling_average": round(rolling_avg, 2),
                "alert_triggered": bool(alert_triggered),
            }

        # SQLite path (local dev)
        await StepAggregator.add_step_update(db, update.user_id, update.steps, timestamp)
        current_steps = await StepAggregator.get_current_day_steps(db, update.user_id, current_date)
        rolling_avg, days_count = await StepAggregator.get_rolling_average(db, update.user_id, current_date)

        alerts_triggered = []
        if days_count >= 1:
            alerts_triggered = await alert_manager.check_alerts(db, update.user_id, current_steps, rolling_avg, current_date)

        await db.commit()
        return {
            "status": "success",
            "user_id": update.user_id,
            "steps_added": update.steps,
            "current_day_total": current_steps,
            "rolling_average": round(rolling_avg, 2),
            "alert_triggered": len(alerts_triggered) > 0,
        }
    
    except Exception as e:
        # db is still injected even for Firestore mode; rollback safely
        try:
            await db.rollback()
        except Exception:
            pass
        logger.error(f"Error processing step update: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/users/{user_id}/stats")
async def get_user_stats(
    user_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Get current statistics for a user including step counts and alert status."""
    try:
        current_date = date.today()
        if USE_FIRESTORE:
            if firestore_store is None:
                raise RuntimeError("Firestore store not initialized")
            current_steps = await firestore_store.get_current_day_steps(user_id, current_date)
            rolling_avg, days_count = await firestore_store.get_rolling_average(user_id, current_date)
            alert_exists = await firestore_store.alert_exists(user_id, current_date, "rolling_average_exceeded")
            threshold_exceeded = current_steps > rolling_avg if rolling_avg > 0 else False
            return UserStatsResponse(
                user_id=user_id,
                current_day_steps=current_steps,
                current_date=str(current_date),
                rolling_average=round(rolling_avg, 2),
                days_in_average=days_count,
                alert_triggered=alert_exists,
                threshold_exceeded=threshold_exceeded,
            )

        current_steps = await StepAggregator.get_current_day_steps(db, user_id, current_date)
        rolling_avg, days_count = await StepAggregator.get_rolling_average(db, user_id, current_date)

        from server.models import Alert
        from sqlalchemy import select, and_
        alert_result = await db.execute(
            select(Alert).where(
                and_(
                    Alert.user_id == user_id,
                    Alert.date == current_date,
                    Alert.alert_type == "rolling_average_exceeded",
                )
            )
        )
        alert_exists = alert_result.scalar_one_or_none() is not None
        threshold_exceeded = current_steps > rolling_avg if rolling_avg > 0 else False
        return UserStatsResponse(
            user_id=user_id,
            current_day_steps=current_steps,
            current_date=str(current_date),
            rolling_average=round(rolling_avg, 2),
            days_in_average=days_count,
            alert_triggered=alert_exists,
            threshold_exceeded=threshold_exceeded,
        )
    
    except Exception as e:
        logger.error(f"Error getting user stats: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/users/{user_id}/history")
async def get_user_history(
    user_id: str,
    days: int = 7,
    db: AsyncSession = Depends(get_db)
):
    """Get step history for a user (last N days)."""
    try:
        if USE_FIRESTORE:
            if firestore_store is None:
                raise RuntimeError("Firestore store not initialized")
            history = await firestore_store.get_recent_history(user_id, days)
        else:
            history = await StepAggregator.get_recent_history(db, user_id, days)
        return HistoryResponse(user_id=user_id, history=history)
    
    except Exception as e:
        logger.error(f"Error getting user history: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
