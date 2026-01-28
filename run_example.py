"""
Example simulation script demonstrating the Patient Activity Monitoring System.
This script runs a short simulation to demonstrate the system's capabilities.
"""
import asyncio
import aiohttp
from datetime import datetime, timedelta
import logging
import random

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

SERVER_URL = "http://localhost:8000"


async def simulate_user_with_history(user_id: str, days_of_history: int = 7):
    """
    Simulate a user with historical data to demonstrate alert triggering.
    Creates past days of data, then sends current day updates.
    """
    async with aiohttp.ClientSession() as session:
        logger.info(f"\n=== Simulating User: {user_id} ===")
        
        # Create historical data (past 7 days)
        # Each day gets a consistent step count
        base_steps_per_day = 5000  # Base daily steps
        daily_variance = 500
        
        for day_offset in range(days_of_history, 0, -1):
            target_date = datetime.utcnow() - timedelta(days=day_offset)
            # Simulate a day's worth of updates (every 5 seconds = ~17280 updates/day)
            # For efficiency, we'll simulate with larger batches
            steps_per_update = (base_steps_per_day + random.randint(
                -daily_variance, daily_variance
            )) // 100  # Distribute across 100 updates
            
            for update_num in range(100):
                update_time = target_date + timedelta(
                    seconds=update_num * 864  # Spread across the day
                )
                payload = {
                    "user_id": user_id,
                    "steps": steps_per_update,
                    "timestamp": update_time.isoformat() + "Z"
                }
                
                try:
                    async with session.post(
                        f"{SERVER_URL}/api/steps",
                        json=payload,
                        timeout=aiohttp.ClientTimeout(total=5)
                    ) as response:
                        if response.status != 200:
                            logger.warning(f"Failed to send historical update")
                except Exception as e:
                    logger.warning(f"Error sending historical update: {e}")
        
        logger.info(f"Created {days_of_history} days of history for {user_id}")
        
        # Now send current day updates with higher step count to trigger alert
        logger.info(f"Sending current day updates for {user_id}...")
        current_day_base = base_steps_per_day * 2  # Double the average to trigger alert
        
        for i in range(20):  # Send 20 updates
            steps = current_day_base // 20 + random.randint(-50, 50)
            payload = {
                "user_id": user_id,
                "steps": steps,
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }
            
            try:
                async with session.post(
                    f"{SERVER_URL}/api/steps",
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=5)
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        if result.get("alert_triggered"):
                            logger.info(
                                f"🚨 ALERT TRIGGERED for {user_id}! "
                                f"Current: {result.get('current_day_total')}, "
                                f"Average: {result.get('rolling_average')}"
                            )
                    await asyncio.sleep(0.5)  # Small delay between updates
            except Exception as e:
                logger.warning(f"Error sending update: {e}")
        
        # Get final stats
        async with session.get(
            f"{SERVER_URL}/api/users/{user_id}/stats"
        ) as response:
            if response.status == 200:
                stats = await response.json()
                logger.info(f"\nFinal Stats for {user_id}:")
                logger.info(f"  Current Day Steps: {stats['current_day_steps']}")
                logger.info(f"  7-Day Average: {stats['rolling_average']:.2f}")
                logger.info(f"  Alert Triggered: {stats['alert_triggered']}")
                logger.info(f"  Threshold Exceeded: {stats['threshold_exceeded']}")


async def check_server():
    """Check if server is running."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{SERVER_URL}/health",
                timeout=aiohttp.ClientTimeout(total=5)
            ) as response:
                return response.status == 200
    except Exception:
        return False


async def main():
    """Run example simulation."""
    logger.info("=" * 60)
    logger.info("Patient Activity Monitoring System - Example Run")
    logger.info("=" * 60)
    
    # Check server
    logger.info("\nChecking server availability...")
    if not await check_server():
        logger.error(f"Server at {SERVER_URL} is not running!")
        logger.error("Please start the server first:")
        logger.error("  python -m server.main")
        return
    
    logger.info("Server is running!\n")
    
    # Simulate a few users
    users = ["demo_user_1", "demo_user_2", "demo_user_3"]
    
    for user_id in users:
        await simulate_user_with_history(user_id, days_of_history=7)
        await asyncio.sleep(1)  # Small delay between users
    
    logger.info("\n" + "=" * 60)
    logger.info("Example simulation complete!")
    logger.info("=" * 60)
    logger.info("\nYou can continue sending updates using:")
    logger.info("  python -m client.simulator --users 5")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("\nSimulation interrupted")
