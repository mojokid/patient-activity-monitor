"""
Client simulator for Patient Activity Monitoring System.
Simulates multiple hearing aid devices sending step count updates.
"""
import asyncio
import aiohttp
import argparse
import random
import logging
from datetime import datetime
from typing import List
import sys
from collections import deque
import os

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class StepSimulator:
    """Simulates a single user's step count updates."""
    
    def __init__(
        self,
        user_id: str,
        base_url: str,
        update_interval: float = 5.0,
        base_steps_per_update: int = 10,
        step_variance: int = 5
    ):
        self.user_id = user_id
        self.base_url = base_url.rstrip('/')
        self.update_interval = update_interval
        self.base_steps_per_update = base_steps_per_update
        self.step_variance = step_variance
        self.running = False
        self.total_sent = 0
        self.total_failed = 0
        self.consecutive_failures = 0
        # Buffer unsent updates to avoid data loss during temporary interruptions
        self._pending = deque()
        
    def _enqueue_update(self) -> None:
        """Generate and queue a step update (buffered)."""
        steps = max(
            0,
            self.base_steps_per_update
            + random.randint(-self.step_variance, self.step_variance),
        )
        self._pending.append(
            {
                "user_id": self.user_id,
                "steps": steps,
                "timestamp": datetime.utcnow().isoformat() + "Z",
            }
        )

    async def _flush_one(self, session: aiohttp.ClientSession) -> bool:
        """Try sending the oldest queued update. Returns True on success."""
        if not self._pending:
            return True

        payload = self._pending[0]

        try:
            async with session.post(
                f"{self.base_url}/api/steps",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=5),
                headers={"Connection": "keep-alive"},
            ) as response:
                if response.status == 200:
                    self.total_sent += 1
                    self.consecutive_failures = 0
                    result = await response.json()
                    if result.get("alert_triggered"):
                        logger.info(
                            f"User {self.user_id}: Alert triggered! "
                            f"Current: {result.get('current_day_total')}, "
                            f"Average: {result.get('rolling_average')}"
                        )
                    # Dequeue only after confirmed success
                    self._pending.popleft()
                    return True
                else:
                    self.total_failed += 1
                    self.consecutive_failures += 1
                    logger.warning(
                        f"User {self.user_id}: Failed to send update. "
                        f"Status: {response.status}"
                    )
                    return False
                    
        except asyncio.TimeoutError:
            self.total_failed += 1
            self.consecutive_failures += 1
            logger.warning(f"User {self.user_id}: Request timeout")
            return False
            
        except aiohttp.ClientError as e:
            self.total_failed += 1
            self.consecutive_failures += 1
            logger.warning(f"User {self.user_id}: Connection error: {e}")
            return False
            
        except Exception as e:
            self.total_failed += 1
            self.consecutive_failures += 1
            logger.error(f"User {self.user_id}: Unexpected error: {e}")
            return False
    
    async def run(self, session: aiohttp.ClientSession, duration: float = None):
        """Run the simulator for a specified duration or indefinitely (buffered + retry)."""
        self.running = True

        start_time = asyncio.get_event_loop().time()

        while self.running:
            # Always enqueue the next tick's update (so we don't lose it if network is down)
            self._enqueue_update()

            # Try to flush pending updates. On success, keep flushing quickly to catch up.
            success = await self._flush_one(session)
            if success:
                # If we have backlog, drain a bit without waiting full interval.
                drain_budget = 10
                while self._pending and drain_budget > 0:
                    if not await self._flush_one(session):
                        break
                    drain_budget -= 1

            # Exponential backoff on consecutive failures (network resilience)
            if not success and self.consecutive_failures > 0:
                backoff_delay = min(2 ** self.consecutive_failures, 30)
                logger.info(
                    f"User {self.user_id}: Backing off for {backoff_delay}s "
                    f"after {self.consecutive_failures} failures "
                    f"(pending={len(self._pending)})"
                )
                await asyncio.sleep(backoff_delay)
            else:
                await asyncio.sleep(self.update_interval)

            # Check duration limit
            if duration:
                elapsed = asyncio.get_event_loop().time() - start_time
                if elapsed >= duration:
                    break
        
        logger.info(
            f"User {self.user_id} stopped. "
            f"Sent: {self.total_sent}, Failed: {self.total_failed}, Pending: {len(self._pending)}"
        )
    
    def stop(self):
        """Stop the simulator."""
        self.running = False


async def run_multiple_simulators(
    num_users: int,
    base_url: str,
    duration: float = None,
    update_interval: float = 5.0
):
    """Run multiple user simulators concurrently."""
    simulators: List[StepSimulator] = []
    
    # Create simulators with varying step patterns
    for i in range(num_users):
        user_id = f"user_{i+1:04d}"
        # Vary base steps per user (some users more active than others)
        base_steps = random.randint(5, 20)
        simulator = StepSimulator(
            user_id=user_id,
            base_url=base_url,
            update_interval=update_interval,
            base_steps_per_update=base_steps,
            step_variance=5
        )
        simulators.append(simulator)
    
    logger.info(f"Starting {num_users} user simulators...")
    logger.info(f"Update interval: {update_interval}s")
    logger.info(f"Server URL: {base_url}")
    
    # Shared session. On Windows, disabling connection reuse tends to avoid sporadic
    # WinError 10053/64 aborts on localhost due to keep-alive sockets being reset.
    is_windows = os.name == "nt"
    connector = aiohttp.TCPConnector(
        limit=100,
        ttl_dns_cache=300,
        enable_cleanup_closed=True,
        force_close=is_windows,
    )
    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        # Run all simulators concurrently
        tasks = [sim.run(session, duration) for sim in simulators]
        try:
            await asyncio.gather(*tasks)
        except KeyboardInterrupt:
            logger.info("Stopping simulators...")
            for sim in simulators:
                sim.stop()
            await asyncio.gather(*tasks, return_exceptions=True)
    
    # Print summary
    total_sent = sum(s.total_sent for s in simulators)
    total_failed = sum(s.total_failed for s in simulators)
    total_pending = sum(len(s._pending) for s in simulators)
    logger.info(f"\n=== Simulation Summary ===")
    logger.info(f"Total updates sent: {total_sent}")
    logger.info(f"Total updates failed: {total_failed}")
    logger.info(f"Total updates pending (buffered): {total_pending}")
    logger.info(f"Success rate: {total_sent/(total_sent+total_failed)*100:.1f}%" if (total_sent+total_failed) > 0 else "N/A")


async def check_server_health(base_url: str) -> bool:
    """Check if server is available."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{base_url}/health",
                timeout=aiohttp.ClientTimeout(total=5)
            ) as response:
                return response.status == 200
    except Exception as e:
        logger.error(f"Server health check failed: {e}")
        return False


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Simulate multiple hearing aid devices sending step updates"
    )
    parser.add_argument(
        "--users",
        type=int,
        default=5,
        help="Number of users to simulate (default: 5)"
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Duration to run simulation in seconds (default: infinite)"
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=5.0,
        help="Update interval in seconds (default: 5.0)"
    )
    parser.add_argument(
        "--url",
        type=str,
        default="http://localhost:8000",
        help="Server base URL (default: http://localhost:8000)"
    )
    
    args = parser.parse_args()
    
    # Check server health
    logger.info("Checking server health...")
    if not await check_server_health(args.url):
        logger.error(f"Server at {args.url} is not available!")
        logger.error("Please make sure the server is running.")
        sys.exit(1)
    
    logger.info("Server is healthy. Starting simulation...")
    
    # Run simulation
    await run_multiple_simulators(
        num_users=args.users,
        base_url=args.url,
        duration=args.duration,
        update_interval=args.interval
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Simulation interrupted by user")
