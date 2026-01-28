"""
Extensible alert system for monitoring step count thresholds.
"""
from datetime import date, datetime
from sqlalchemy.ext.asyncio import AsyncSession
from server.models import Alert
from typing import Protocol, Optional
import logging

logger = logging.getLogger(__name__)


class AlertHandler(Protocol):
    """Protocol for alert handlers - allows extensible alert types."""
    
    async def check_and_trigger(
        self,
        session: AsyncSession,
        user_id: str,
        current_steps: int,
        threshold_value: float,
        target_date: date
    ) -> Optional[Alert]:
        """Check condition and create alert if threshold is exceeded."""
        ...


class RollingAverageAlertHandler:
    """Alert handler for 7-day rolling average threshold."""
    
    async def check_and_trigger(
        self,
        session: AsyncSession,
        user_id: str,
        current_steps: int,
        threshold_value: float,
        target_date: date
    ) -> Optional[Alert]:
        """
        Check if current day's steps exceed the 7-day rolling average.
        Only creates one alert per day per user.
        """
        # Check if alert already exists for this user/date/type
        from sqlalchemy import select, and_
        
        existing = await session.execute(
            select(Alert).where(
                and_(
                    Alert.user_id == user_id,
                    Alert.date == target_date,
                    Alert.alert_type == "rolling_average_exceeded"
                )
            )
        )
        
        if existing.scalar_one_or_none():
            # Alert already exists for today
            return None
        
        # Check if threshold is exceeded
        if current_steps > threshold_value and threshold_value > 0:
            alert = Alert(
                user_id=user_id,
                alert_type="rolling_average_exceeded",
                current_steps=current_steps,
                threshold_value=threshold_value,
                date=target_date
            )
            session.add(alert)
            
            logger.info(
                f"ALERT: User {user_id} exceeded 7-day average. "
                f"Current: {current_steps}, Average: {threshold_value:.2f}"
            )
            
            return alert
        
        return None


class AlertManager:
    """Manages multiple alert handlers and coordinates alert checking."""
    
    def __init__(self):
        self.handlers: list[AlertHandler] = []
        self._register_default_handlers()
    
    def _register_default_handlers(self):
        """Register default alert handlers."""
        self.handlers.append(RollingAverageAlertHandler())
    
    def register_handler(self, handler: AlertHandler):
        """Register a new alert handler for extensibility."""
        self.handlers.append(handler)
    
    async def check_alerts(
        self,
        session: AsyncSession,
        user_id: str,
        current_steps: int,
        threshold_value: float,
        target_date: date
    ) -> list[Alert]:
        """
        Check all registered alert handlers and trigger alerts as needed.
        Returns list of created alerts.
        """
        alerts = []
        for handler in self.handlers:
            alert = await handler.check_and_trigger(
                session, user_id, current_steps, threshold_value, target_date
            )
            if alert:
                alerts.append(alert)
        return alerts


# Global alert manager instance
alert_manager = AlertManager()
