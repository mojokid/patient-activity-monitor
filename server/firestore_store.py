"""
Firestore-backed storage for step aggregation and alerting.

This is used for Cloud Run deployments where local SQLite is not durable.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple, List, Dict

from google.cloud import firestore


def _iso_day(d: date) -> str:
    return d.isoformat()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class FirestoreConfig:
    # Collection root for all users
    users_collection: str = "users"


class FirestoreStepStore:
    """
    Stores per-user daily aggregates and alerts in Firestore.

    Data model:
    - users/{userId}/daily/{YYYY-MM-DD} => {date: "YYYY-MM-DD", total_steps: int, updated_at: timestamp}
    - users/{userId}/alerts/{YYYY-MM-DD}_rolling_average_exceeded => {date, type, current_steps, threshold_value, created_at}
    """

    def __init__(self, project_id: Optional[str] = None, cfg: Optional[FirestoreConfig] = None):
        self._client = firestore.Client(project=project_id)  # uses ADC on Cloud Run
        self._cfg = cfg or FirestoreConfig()

    def _user_doc(self, user_id: str):
        return self._client.collection(self._cfg.users_collection).document(user_id)

    def _daily_doc(self, user_id: str, d: date):
        return self._user_doc(user_id).collection("daily").document(_iso_day(d))

    def _alert_doc(self, user_id: str, d: date, alert_type: str):
        return self._user_doc(user_id).collection("alerts").document(f"{_iso_day(d)}_{alert_type}")

    def add_steps_sync(self, user_id: str, steps: int, ts: datetime) -> int:
        """Increment daily total and return the new total."""
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        d = ts.date()
        doc_ref = self._daily_doc(user_id, d)

        @firestore.transactional
        def _txn(txn: firestore.Transaction) -> int:
            snap = doc_ref.get(transaction=txn)
            prev = int(snap.get("total_steps") or 0) if snap.exists else 0
            new_total = prev + int(steps)
            txn.set(
                doc_ref,
                {
                    "date": _iso_day(d),
                    "total_steps": new_total,
                    "updated_at": _utc_now(),
                },
                merge=True,
            )
            return new_total

        txn = self._client.transaction()
        return _txn(txn)

    def get_current_day_steps_sync(self, user_id: str, d: Optional[date] = None) -> int:
        d = d or date.today()
        snap = self._daily_doc(user_id, d).get()
        if not snap.exists:
            return 0
        return int(snap.get("total_steps") or 0)

    def get_recent_history_sync(self, user_id: str, days: int = 7) -> List[Dict]:
        # Query latest N daily docs ordered by date desc (ISO date strings sort lexicographically)
        daily = (
            self._user_doc(user_id)
            .collection("daily")
            .order_by("date", direction=firestore.Query.DESCENDING)
            .limit(days + 1)  # include today if present
            .stream()
        )
        out = []
        for snap in daily:
            data = snap.to_dict() or {}
            out.append({"date": data.get("date", snap.id), "total_steps": int(data.get("total_steps") or 0)})
        return out

    def get_rolling_average_sync(self, user_id: str, end_date: Optional[date] = None) -> Tuple[float, int]:
        """
        Average of the 7 days BEFORE end_date (excludes end_date).
        Returns (avg, day_count).
        """
        end_date = end_date or date.today()
        start_date = end_date - timedelta(days=7)
        q = (
            self._user_doc(user_id)
            .collection("daily")
            .where("date", ">=", _iso_day(start_date))
            .where("date", "<", _iso_day(end_date))
            .stream()
        )
        totals = []
        for snap in q:
            data = snap.to_dict() or {}
            totals.append(int(data.get("total_steps") or 0))
        if not totals:
            return (0.0, 0)
        return (sum(totals) / len(totals), len(totals))

    def alert_exists_sync(self, user_id: str, d: date, alert_type: str) -> bool:
        return self._alert_doc(user_id, d, alert_type).get().exists

    def maybe_create_rolling_avg_alert_sync(
        self,
        user_id: str,
        d: date,
        current_steps: int,
        rolling_avg: float,
    ) -> bool:
        """
        Create one alert per user/day if current_steps > rolling_avg and rolling_avg > 0.
        Returns True if created.
        """
        alert_type = "rolling_average_exceeded"
        doc_ref = self._alert_doc(user_id, d, alert_type)

        @firestore.transactional
        def _txn(txn: firestore.Transaction) -> bool:
            snap = doc_ref.get(transaction=txn)
            if snap.exists:
                return False
            if not (rolling_avg > 0 and current_steps > rolling_avg):
                return False
            txn.set(
                doc_ref,
                {
                    "date": _iso_day(d),
                    "alert_type": alert_type,
                    "current_steps": int(current_steps),
                    "threshold_value": float(rolling_avg),
                    "created_at": _utc_now(),
                },
            )
            return True

        txn = self._client.transaction()
        return _txn(txn)

    # ---- async wrappers (so FastAPI endpoints remain async) ----
    async def add_steps(self, user_id: str, steps: int, ts: datetime) -> int:
        return await asyncio.to_thread(self.add_steps_sync, user_id, steps, ts)

    async def get_current_day_steps(self, user_id: str, d: Optional[date] = None) -> int:
        return await asyncio.to_thread(self.get_current_day_steps_sync, user_id, d)

    async def get_recent_history(self, user_id: str, days: int = 7) -> List[Dict]:
        return await asyncio.to_thread(self.get_recent_history_sync, user_id, days)

    async def get_rolling_average(self, user_id: str, end_date: Optional[date] = None) -> Tuple[float, int]:
        return await asyncio.to_thread(self.get_rolling_average_sync, user_id, end_date)

    async def alert_exists(self, user_id: str, d: date, alert_type: str) -> bool:
        return await asyncio.to_thread(self.alert_exists_sync, user_id, d, alert_type)

    async def maybe_create_rolling_avg_alert(self, user_id: str, d: date, current_steps: int, rolling_avg: float) -> bool:
        return await asyncio.to_thread(self.maybe_create_rolling_avg_alert_sync, user_id, d, current_steps, rolling_avg)

