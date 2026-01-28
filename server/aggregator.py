"""
Step aggregation and rolling average computation logic.
"""
from datetime import date, datetime, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from server.models import StepUpdate, DailyAggregate
from typing import Optional, Tuple


class StepAggregator:
    """Handles efficient step count aggregation and rolling average calculations."""
    
    @staticmethod
    async def add_step_update(
        session: AsyncSession,
        user_id: str,
        steps: int,
        timestamp: datetime
    ) -> None:
        """
        Add a step update and immediately update the daily aggregate.
        This ensures we always have up-to-date daily totals.
        """
        # Store raw update
        update = StepUpdate(
            user_id=user_id,
            steps=steps,
            timestamp=timestamp
        )
        session.add(update)
        
        # Update daily aggregate
        update_date = timestamp.date()
        await StepAggregator._update_daily_aggregate(
            session, user_id, update_date, steps
        )
    
    @staticmethod
    async def _update_daily_aggregate(
        session: AsyncSession,
        user_id: str,
        date: date,
        steps: int
    ) -> None:
        """Update or create daily aggregate for a user."""
        # Try to get existing aggregate
        result = await session.execute(
            select(DailyAggregate).where(
                and_(
                    DailyAggregate.user_id == user_id,
                    DailyAggregate.date == date
                )
            )
        )
        aggregate = result.scalar_one_or_none()
        
        if aggregate:
            # Update existing
            aggregate.total_steps += steps
            aggregate.updated_at = datetime.utcnow()
        else:
            # Create new
            aggregate = DailyAggregate(
                user_id=user_id,
                date=date,
                total_steps=steps
            )
            session.add(aggregate)
    
    @staticmethod
    async def get_current_day_steps(
        session: AsyncSession,
        user_id: str,
        target_date: Optional[date] = None
    ) -> int:
        """Get total steps for the current day (or specified date)."""
        if target_date is None:
            target_date = date.today()
        
        result = await session.execute(
            select(DailyAggregate.total_steps).where(
                and_(
                    DailyAggregate.user_id == user_id,
                    DailyAggregate.date == target_date
                )
            )
        )
        total = result.scalar_one_or_none()
        return total if total is not None else 0
    
    @staticmethod
    async def get_rolling_average(
        session: AsyncSession,
        user_id: str,
        end_date: Optional[date] = None
    ) -> Tuple[float, int]:
        """
        Calculate 7-day rolling average for a user.
        Returns: (average, number_of_days_used)
        
        Uses the 7 days BEFORE end_date (not including end_date itself).
        If fewer than 7 days of data exist, uses available days.
        """
        if end_date is None:
            end_date = date.today()
        
        # Get 7 days before end_date (not including end_date)
        start_date = end_date - timedelta(days=7)
        
        result = await session.execute(
            select(
                func.avg(DailyAggregate.total_steps).label('avg_steps'),
                func.count(DailyAggregate.id).label('day_count')
            ).where(
                and_(
                    DailyAggregate.user_id == user_id,
                    DailyAggregate.date >= start_date,
                    DailyAggregate.date < end_date
                )
            )
        )
        
        row = result.first()
        if row and row.day_count > 0:
            avg_steps = float(row.avg_steps) if row.avg_steps else 0.0
            return (avg_steps, row.day_count)
        else:
            return (0.0, 0)
    
    @staticmethod
    async def get_recent_history(
        session: AsyncSession,
        user_id: str,
        days: int = 7
    ) -> list:
        """Get step history for the last N days."""
        end_date = date.today()
        start_date = end_date - timedelta(days=days)
        
        result = await session.execute(
            select(DailyAggregate).where(
                and_(
                    DailyAggregate.user_id == user_id,
                    DailyAggregate.date >= start_date,
                    DailyAggregate.date <= end_date
                )
            ).order_by(DailyAggregate.date.desc())
        )
        
        aggregates = result.scalars().all()
        return [
            {
                "date": str(agg.date),
                "total_steps": agg.total_steps
            }
            for agg in aggregates
        ]
