# Design Document: Patient Activity Monitoring System

## Overview

This document describes the design and architecture of the Patient Activity Monitoring System, a scalable solution for monitoring step data from hearing aid devices with real-time aggregation and alerting capabilities.

## Architecture

### High-Level Design

The system follows a client-server architecture with the following components:

1. **Server (Backend)**: FastAPI-based REST API that receives, stores, and processes step updates
2. **Client Simulator**: Python script that simulates multiple hearing aid devices sending step updates
3. **Database**: SQLite (easily replaceable with PostgreSQL/MySQL for production)
4. **Alert System**: Extensible event-driven alert mechanism

### Technology Stack

- **Language**: Python 3.9+
- **Server Framework**: FastAPI (async/await for high concurrency)
- **Database**: SQLite with aiosqlite (async SQLite driver)
- **ORM**: SQLAlchemy 2.0 (async support)
- **Client**: aiohttp (async HTTP client)
- **Data Validation**: Pydantic

## Design Decisions

### 1. Async/Await Architecture

**Decision**: Use Python's async/await throughout the system.

**Rationale**:
- Enables handling thousands of concurrent connections efficiently
- Low latency for processing updates from multiple users
- Non-blocking I/O prevents bottlenecks when scaling to 100K+ users
- FastAPI's async support provides excellent performance

### 2. Two-Tier Data Model

**Decision**: Store both raw step updates and daily aggregates.

**Rationale**:
- **Raw Updates (`StepUpdate`)**: Provides audit trail and allows reprocessing if needed
- **Daily Aggregates (`DailyAggregate`)**: Pre-computed daily totals enable fast rolling average calculations without scanning millions of raw records
- Trade-off: Slight write overhead for significant read performance improvement
- For 100K users with updates every 5 seconds, raw table grows quickly; aggregates keep query performance constant

### 3. Incremental Aggregation

**Decision**: Update daily aggregates immediately on each step update.

**Rationale**:
- Real-time aggregation ensures current day totals are always up-to-date
- No need for batch processing jobs
- Enables immediate alert checking
- Atomic updates prevent race conditions

### 4. Rolling Average Calculation

**Decision**: Calculate 7-day rolling average using daily aggregates, excluding current day.

**Rationale**:
- Uses the 7 days BEFORE the current date (not including current day)
- This ensures we compare current day's progress against historical baseline
- SQL aggregation is efficient even with millions of daily aggregate records
- Indexed queries (`user_id`, `date`) ensure O(log n) lookup time

### 5. Extensible Alert System

**Decision**: Implement alert system using Protocol-based handlers with a manager pattern.

**Rationale**:
- **Protocol (`AlertHandler`)**: Defines interface for alert types
- **AlertManager**: Coordinates multiple alert handlers
- Easy to add new alert types (e.g., absolute thresholds, trend detection) without modifying core logic
- Follows Open/Closed Principle: open for extension, closed for modification

### 6. Network Resilience in Client

**Decision**: Implement exponential backoff retry logic in client simulator.

**Rationale**:
- Simulates real-world network conditions
- Prevents data loss during temporary outages
- Exponential backoff prevents overwhelming server during recovery
- Connection pooling reduces overhead

### 7. Database Choice

**Decision**: SQLite for development, easily swappable to PostgreSQL/MySQL.

**Rationale**:
- SQLite: Zero configuration, perfect for local development and demo
- SQLAlchemy abstraction allows switching databases with minimal code changes
- For production at scale, PostgreSQL would provide:
  - Better concurrent write performance
  - Partitioning capabilities
  - Advanced indexing options

## Scalability Considerations

### Handling 100K Users

1. **Database Indexing**:
   - Indexes on `(user_id, timestamp)` and `(user_id, date)` ensure fast lookups
   - Composite indexes optimize common query patterns

2. **Async Processing**:
   - FastAPI handles thousands of concurrent requests
   - No blocking operations in request path
   - Database connection pooling prevents connection exhaustion

3. **Efficient Aggregation**:
   - Daily aggregates reduce data volume by ~17,280x (updates every 5 seconds)
   - Rolling average queries scan at most 7 records per user
   - No full table scans required

4. **Partitioning Strategy** (Future Enhancement):
   - Partition `DailyAggregate` table by date or user_id range
   - Archive old `StepUpdate` records after aggregation
   - Use time-series database (e.g., TimescaleDB) for better performance

### Performance Optimizations

1. **Batch Writes**: Could batch multiple updates per user in a single transaction
2. **Caching**: Redis cache for frequently accessed user stats
3. **Read Replicas**: Separate read/write databases for high read loads
4. **Message Queue**: Use Kafka/RabbitMQ for decoupling ingestion from processing

## Data Model

### Tables

1. **`step_updates`**: Raw step count updates
   - Stores every update from clients
   - Indexed by `user_id` and `timestamp`

2. **`daily_aggregates`**: Daily step totals per user
   - Unique constraint on `(user_id, date)`
   - Updated incrementally on each step update
   - Enables fast rolling average calculation

3. **`alerts`**: Alert records
   - Tracks when alerts were triggered
   - Prevents duplicate alerts per day per user
   - Indexed for fast lookup

## API Design

### Endpoints

- `POST /api/steps`: Submit step update (main ingestion endpoint)
- `GET /api/users/{user_id}/stats`: Get current statistics
- `GET /api/users/{user_id}/history`: Get historical data
- `GET /health`: Health check

### Request/Response Format

- JSON-based REST API
- Pydantic models ensure type safety and validation
- Consistent error handling with appropriate HTTP status codes

## Alert Logic

### Current Implementation

- **Trigger Condition**: Current day's total steps > 7-day rolling average
- **Frequency**: One alert per user per day (prevents spam)
- **Calculation**: Average of 7 days before current date (excludes current day)

### Extensibility

New alert types can be added by:
1. Creating a new handler class implementing `AlertHandler` protocol
2. Registering it with `AlertManager.register_handler()`
3. No changes needed to core aggregation or API code

Example future alert types:
- Absolute threshold (e.g., > 10,000 steps)
- Trend detection (e.g., 3 consecutive days of decline)
- Time-based alerts (e.g., no steps after 2 PM)

## Assumptions and Limitations

### Assumptions

1. **Time Zone**: All timestamps in UTC (could be enhanced with user timezone support)
2. **Step Updates**: Updates arrive in chronological order (handled by client timestamp)
3. **Data Integrity**: Single server instance (for production, would need distributed locking)
4. **Alert Delivery**: Logging alerts (could integrate with email/SMS/webhook)

### Limitations

1. **SQLite**: Not ideal for high-concurrency writes (acceptable for demo, PostgreSQL recommended for production)
2. **No Authentication**: Security not implemented (as per assignment requirements)
3. **Single Instance**: No horizontal scaling (would need load balancer + shared database)
4. **No Data Retention**: No automatic cleanup of old data (would need archival strategy)

## Future Enhancements

1. **Additional Metrics**: Sleep time, acoustic snapshots (modular design supports this)
2. **Real-time Streaming**: WebSocket support for live updates
3. **Dashboard**: Web UI for monitoring and visualization
4. **Cloud Deployment**: Docker containers, Kubernetes orchestration
5. **Monitoring**: Metrics collection (Prometheus), distributed tracing
6. **Data Pipeline**: Stream processing with Apache Kafka/Flink for real-time analytics

## Conclusion

This design prioritizes:
- **Scalability**: Async architecture handles high concurrency
- **Performance**: Efficient aggregation and indexing
- **Maintainability**: Clean separation of concerns, extensible alert system
- **Correctness**: Atomic updates, proper error handling

The system is designed to scale to 100K+ users while maintaining low latency and providing a foundation for future feature additions.
