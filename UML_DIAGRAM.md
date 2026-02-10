# Patient Activity Monitor - UML Diagram

## Component Diagram (Modules & Dependencies)

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT (simulator.py)                               │
├─────────────────────────────────────────────────────────────────────────────────┤
│  StepSimulator                                                                   │
│  ├── _enqueue_update()                                                           │
│  ├── _flush_one()        ──────► HTTP POST /api/steps                           │
│  └── run()                                                                       │
│                                                                                  │
│  run_multiple_simulators()  ◄─── main()                                          │
│  check_server_health()     ──────► HTTP GET /health                             │
└─────────────────────────────────────────────────────────────────────────────────┘
                                          │
                                          │ HTTP
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              SERVER (main.py)                                    │
├─────────────────────────────────────────────────────────────────────────────────┤
│  FastAPI app                                                                     │
│  ├── POST /api/steps       ──► submit_steps()                                   │
│  ├── GET /api/users/{id}/stats  ──► get_user_stats()                            │
│  └── GET /api/users/{id}/history ──► get_user_history()                          │
│                                                                                  │
│  Pydantic: StepUpdateRequest, UserStatsResponse, HistoryResponse                  │
└─────────────────────────────────────────────────────────────────────────────────┘
        │                    │                    │                    │
        │                    │                    │                    │
        ▼                    ▼                    ▼                    ▼
┌──────────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────────────┐
│  database.py │    │ aggregator.py│    │  alerts.py   │    │ firestore_store  │
│  get_db      │    │ StepAggregator│   │AlertManager  │    │ FirestoreStepStore│
│  init_db     │    │              │    │              │    │ FirestoreConfig  │
└──────────────┘    └──────────────┘    └──────────────┘    └──────────────────┘
        │                    │                    │
        │                    │                    │
        └────────────────────┴────────────────────┘
                                          │
                                          ▼
                                ┌──────────────────┐
                                │   models.py      │
                                │ StepUpdate       │
                                │ DailyAggregate   │
                                │ Alert            │
                                └──────────────────┘
                                (SQLite only; firestore_store does not use it)
```

---

## Class Diagram (Server)

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              server.models                                       │
└─────────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────────┐     ┌─────────────────────┐     ┌─────────────────┐
    │   StepUpdate    │     │  DailyAggregate     │     │     Alert        │
    ├─────────────────┤     ├─────────────────────┤     ├─────────────────┤
    │ id               │     │ id                  │     │ id              │
    │ user_id          │     │ user_id             │     │ user_id         │
    │ steps            │     │ date                │     │ alert_type      │
    │ timestamp        │     │ total_steps         │     │ current_steps   │
    └─────────────────┘     │ created_at          │     │ threshold_value │
                            │ updated_at          │     │ date            │
                            └─────────────────────┘     │ created_at     │
                                                        └─────────────────┘
                                    ▲                              ▲
                                    │                              │
                                    │ uses                         │ uses
                                    │                              │
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              server.aggregator                                   │
└─────────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────────────────────────────────┐
    │           StepAggregator                │
    ├─────────────────────────────────────────┤
    │ + add_step_update(session, user_id,     │
    │     steps, timestamp)                   │
    │ - _update_daily_aggregate(session,      │
    │     user_id, date, steps)               │
    │ + get_current_day_steps(session,        │
    │     user_id, target_date)               │
    │ + get_rolling_average(session,          │
    │     user_id, end_date)                  │
    │ + get_recent_history(session,           │
    │     user_id, days)                      │
    └─────────────────────────────────────────┘
                │
                │ receives AsyncSession from
                ▼
    ┌─────────────────────────────────────────┐
    │         database.get_db                 │
    │  yields AsyncSession                    │
    └─────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────────┐
│                              server.alerts                                       │
└─────────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────────────────┐
    │   «Protocol»            │
    │   AlertHandler          │
    ├─────────────────────────┤
    │ + check_and_trigger(...) │
    └─────────────────────────┘
                △
                │ implements
                │
    ┌─────────────────────────────────────────┐
    │   RollingAverageAlertHandler            │
    ├─────────────────────────────────────────┤
    │ + check_and_trigger(...)                 │
    └─────────────────────────────────────────┘
                │
                │ registered in
                ▼
    ┌─────────────────────────────────────────┐
    │           AlertManager                  │
    ├─────────────────────────────────────────┤
    │ - handlers: list[AlertHandler]          │
    │ + register_handler(handler)             │
    │ + check_alerts(session, user_id,       │
    │     current_steps, threshold, date)    │
    └─────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────────┐
│                              server.firestore_store                              │
└─────────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────────────────────────────────┐
    │   FirestoreConfig                       │
    ├─────────────────────────────────────────┤
    │ + users_collection: str = "users"       │
    └─────────────────────────────────────────┘
                │
                │ optional config for
                ▼
    ┌─────────────────────────────────────────┐
    │      FirestoreStepStore                 │
    ├─────────────────────────────────────────┤
    │ - _client: firestore.Client             │
    │ - _cfg: FirestoreConfig                 │
    │ - _user_doc(user_id)                    │
    │ - _daily_doc(user_id, date)             │
    │ - _alert_doc(user_id, date, type)      │
    │ + add_steps_sync(...)                   │
    │ + get_current_day_steps_sync(...)       │
    │ + get_recent_history_sync(...)          │
    │ + get_rolling_average_sync(...)         │
    │ + alert_exists_sync(...)                │
    │ + maybe_create_rolling_avg_alert_sync() │
    │ + add_steps() [async wrapper]           │
    │ + get_current_day_steps() [async]       │
    │ ... (other async wrappers)              │
    └─────────────────────────────────────────┘
```

---

## Sequence Diagram: Submit Steps (SQLite Mode)

```
Client          main.py         get_db         StepAggregator    alert_manager     database
  │                │               │                 │                 │              │
  │  POST /steps   │               │                 │                 │              │
  │───────────────►│               │                 │                 │              │
  │                │ get session   │                 │                 │              │
  │                │──────────────►│                 │                 │              │
  │                │◄──────────────│                 │                 │              │
  │                │  add_step_update(db,...)        │                 │              │
  │                │───────────────────────────────►│                 │              │
  │                │                │                 │ session.add()   │              │
  │                │                │                 │───────────────►│              │
  │                │ get_current_day_steps(db)       │                 │              │
  │                │───────────────────────────────►│                 │              │
  │                │ get_rolling_average(db)         │                 │              │
  │                │───────────────────────────────►│                 │              │
  │                │ check_alerts(db,...)            │                 │              │
  │                │─────────────────────────────────────────────────►│              │
  │                │                │                 │                 │   commit()   │
  │                │                │                 │                 │─────────────►│
  │                │  return JSON   │                 │                 │              │
  │◄───────────────│                │                 │                 │              │
```

---

## Sequence Diagram: Submit Steps (Firestore Mode)

```
Client          main.py         FirestoreStepStore      Firestore (Cloud)
  │                │                    │                      │
  │  POST /steps   │                    │                      │
  │───────────────►│                    │                      │
  │                │ add_steps(...)    │                      │
  │                │──────────────────►│                      │
  │                │                    │ transactional        │
  │                │                    │ read + write         │
  │                │                    │─────────────────────►│
  │                │                    │◄─────────────────────│
  │                │ get_rolling_average()                     │
  │                │──────────────────►│─────────────────────►│
  │                │ maybe_create_rolling_avg_alert()          │
  │                │──────────────────►│─────────────────────►│
  │                │  return JSON       │                      │
  │◄───────────────│                    │                      │
```

---

## Mode Selection (main.py)

```
                    USE_FIRESTORE env var
                            │
              ┌─────────────┴─────────────┐
              │                           │
              ▼                           ▼
        USE_FIRESTORE=1              USE_FIRESTORE=0
              │                           │
              ▼                           ▼
    FirestoreStepStore              StepAggregator
    (Cloud Firestore)               + alert_manager
                                   (SQLite via get_db)
```

---

## Legend

| Symbol | Meaning |
|--------|---------|
| `◄───` | uses / depends on |
| `───►` | calls |
| `«Protocol»` | Interface / Protocol |
| `+` | public method |
| `-` | private method |
