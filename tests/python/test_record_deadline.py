"""Verify the recording deadline at the state and health subscription boundaries."""
import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "python" if (ROOT / "examples" / "python").exists() else ROOT / "python"
sys.path.insert(0, str(EXAMPLES / "revo3"))
import device_diagnostics


class CaptureDeadlineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sub = SimpleNamespace(next=AsyncMock(), close=Mock())
        self.hand = SimpleNamespace(state=SimpleNamespace(subscribe=Mock(return_value=self.sub)),
                                    health=SimpleNamespace(snapshot=AsyncMock()))

    async def stall(self):
        await asyncio.Event().wait()

    async def test_state_stall_obeys_requested_duration(self):
        self.sub.next.side_effect = self.stall
        records = await asyncio.wait_for(device_diagnostics.capture_records(self.hand, 0.02, 50), 0.5)
        self.assertEqual(records, [])
        self.sub.close.assert_called_once()

    async def test_health_stall_preserves_completed_snapshots(self):
        async def health():
            if self.hand.health.snapshot.await_count > 1:
                await self.stall()
            return "health"

        self.hand.health.snapshot.side_effect = health
        with patch.object(device_diagnostics, "snapshot_record", return_value={"sample": 1}):
            records = await asyncio.wait_for(device_diagnostics.capture_records(self.hand, 0.02, 50), 0.5)
        self.assertEqual(records, [{"sample": 1}])
        self.sub.close.assert_called_once()

    async def test_device_timeout_is_not_a_successful_capture(self):
        self.sub.next.side_effect = asyncio.TimeoutError("device timed out")
        with self.assertRaisesRegex(asyncio.TimeoutError, "device timed out"):
            await device_diagnostics.capture_records(self.hand, 10, 1)
        self.sub.close.assert_called_once()

    async def test_caller_cancellation_closes_subscription(self):
        started = asyncio.Event()

        async def receive():
            started.set()
            await self.stall()

        self.sub.next.side_effect = receive
        task = asyncio.create_task(device_diagnostics.capture_records(self.hand, 10, 1))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.sub.close.assert_called_once()

    async def test_invalid_timing_rejected_before_subscription(self):
        for duration, rate in [(0, 1), (float("nan"), 1), (1, 0), (1, float("inf"))]:
            with self.subTest(duration=duration, rate=rate), self.assertRaises(ValueError):
                await device_diagnostics.capture_records(self.hand, duration, rate)
        self.hand.state.subscribe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
