# Patient Activity Monitoring System

A scalable system for monitoring step data from hearing aid devices, with real-time aggregation and alerting capabilities.

## Features

- **Real-time Step Data Collection**: Receives step updates from multiple simulated clients
- **7-Day Rolling Average Calculation**: Efficiently computes rolling averages per user
- **Alert System**: Triggers alerts when current day's steps exceed 7-day average
- **Scalable Architecture**: Designed to handle 100K+ users with low latency
- **Concurrent Processing**: Async/await architecture for handling multiple users simultaneously
- **Network Resilience**: Client automatically retries on connection failures

## Project Structure

```
patient-activity-monitor/
├── server/
│   ├── __init__.py
│   ├── main.py              # FastAPI application entry point
│   ├── database.py          # Database models and session management
│   ├── models.py            # SQLAlchemy models
│   ├── aggregator.py        # Step aggregation and rolling average logic
│   └── alerts.py            # Extensible alert system
├── client/
│   ├── __init__.py
│   └── simulator.py         # Multi-user client simulator
├── requirements.txt
├── README.md
├── DESIGN.md                # Design document
└── run_example.py           # Example simulation script
```

## Setup Instructions

### Prerequisites

- Python 3.9 or higher
- pip (Python package manager)

### Installation

1. Clone or navigate to the project directory:
```bash
cd patient-activity-monitor
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

### Quick Hosted Demo (uses my deployed backend + Firestore)

If you just want to **exercise the system against my running backend and database**, you don’t need any Google Cloud setup:

- **Server** (already running):  
  `https://patient-activity-monitor-391620084738.us-central1.run.app`

- **Run the simulator against my backend**:

```bash
python -m client.simulator --users 5 --duration 60 --url https://patient-activity-monitor-391620084738.us-central1.run.app
```

This sends simulated step data to my deployed API, which writes into my Firestore database.  
You can also hit the public API directly (no auth required) with tools like `curl` or a browser:

```bash
# Health check
curl https://patient-activity-monitor-391620084738.us-central1.run.app/health

# Example user stats (replace user_0001 with any simulated user)
curl https://patient-activity-monitor-391620084738.us-central1.run.app/api/users/user_0001/stats
```

For security reasons, direct console access to the Firestore project is not public, but the API exposes
the relevant statistics and history.

### Running the System Locally

#### Start the Server (local SQLite)

In one terminal window:

```bash
python -m server.main
```

The server will start on `http://localhost:8000`.

#### Run the Client Simulator (local)

In another terminal window:

```bash
python -m client.simulator
```

Or run with custom parameters:

```bash
python -m client.simulator --users 5 --duration 60 --url http://localhost:8000
```

#### Run Example Simulation (local)

```bash
python run_example.py
```

This uses your local server at `http://localhost:8000`.

## Optional: Deploy on Google Cloud (Cloud Run)

Firebase Hosting is for static sites. Since this project is a **Python API server**, the easiest “Firebase/GCP” deployment is **Google Cloud Run** (container).

### Database note (important)

The server supports two modes:
- **Local dev**: SQLite (`steps.db`)
- **Cloud Run persistent**: Firestore (recommended)

To enable Firestore mode, deploy with environment variable `USE_FIRESTORE=1`.

### Deploy steps (free-ish)

1. Install Google Cloud CLI and login:

```bash
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
```

2. Enable APIs:

```bash
gcloud services enable run.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com firestore.googleapis.com
```

3. Create a Firestore database (one-time):
- In Google Cloud Console: Firestore → Create database → **Native mode** → pick region

4. Deploy from the repo root (builds from source and deploys) with Firestore enabled:

```bash
gcloud run deploy patient-activity-monitor --source . --region us-central1 --allow-unauthenticated --set-env-vars USE_FIRESTORE=1
```

5. Cloud Run will output a service URL. For this project, the deployed URL is:

- `https://patient-activity-monitor-391620084738.us-central1.run.app`

Use it with the simulator:

```bash
python -m client.simulator --users 5 --url https://patient-activity-monitor-391620084738.us-central1.run.app
```

## API Endpoints

- `POST /api/steps` - Submit step count update
  - Body: `{"user_id": "user123", "steps": 100, "timestamp": "2024-01-15T10:30:00Z"}`
  
- `GET /api/users/{user_id}/stats` - Get user statistics and current day steps
  - Returns: Current day steps, 7-day average, alert status

- `GET /api/users/{user_id}/history` - Get user's step history (last 7 days)

- `GET /health` - Health check endpoint

## Configuration

The server uses SQLite by default (database file: `steps.db`). For production, you can easily switch to PostgreSQL or MySQL by modifying the database connection string in `server/database.py`.

## Testing

The system includes a client simulator that can simulate multiple users sending step updates concurrently. The simulator:
- Sends updates every 5 seconds per user
- Supports multiple concurrent users
- Automatically retries on network failures
- Simulates realistic step count patterns

## Design Decisions

See `DESIGN.md` for detailed architecture and design decisions.
