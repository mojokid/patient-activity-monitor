"""
Database models for the Patient Activity Monitoring System.
"""
from datetime import date, datetime
from sqlalchemy import Column, String, Integer, Date, DateTime, Index, Float
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.sql import func

Base = declarative_base()


class StepUpdate(Base):
    """Raw step count updates from clients."""
    __tablename__ = "step_updates"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(100), nullable=False, index=True)
    steps = Column(Integer, nullable=False)
    timestamp = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    
    __table_args__ = (
        Index('idx_user_timestamp', 'user_id', 'timestamp'),
    )


class DailyAggregate(Base):
    """Daily aggregated step counts per user."""
    __tablename__ = "daily_aggregates"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(100), nullable=False, index=True)
    date = Column(Date, nullable=False)
    total_steps = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (
        Index('idx_user_date', 'user_id', 'date', unique=True),
    )


class Alert(Base):
    """Alert records for threshold breaches."""
    __tablename__ = "alerts"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(100), nullable=False, index=True)
    alert_type = Column(String(50), nullable=False, default="rolling_average_exceeded")
    current_steps = Column(Integer, nullable=False)
    threshold_value = Column(Float, nullable=False)  # 7-day average
    date = Column(Date, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    __table_args__ = (
        Index('idx_user_date_alert', 'user_id', 'date', 'alert_type'),
    )
