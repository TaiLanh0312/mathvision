import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from ai_capacity import Gate, Busy
from fastapi.testclient import TestClient
from main import app


class CapacityTests(unittest.TestCase):
    def test_parallel_and_window(self):
        gate = Gate(4, 2, .2)
        times = []
        active = peak = 0
        lock = Lock()

        def call():
            nonlocal active, peak
            with lock:
                times.append(time.monotonic())
                active += 1
                peak = max(peak, active)
            time.sleep(.03)
            with lock:
                active -= 1
            return True
        with ThreadPoolExecutor(12) as pool:
            self.assertTrue(all(pool.map(lambda _: gate.generate(call), range(12))))
        self.assertEqual(peak, 2)
        self.assertGreaterEqual(times[4]-times[0], .19)
        self.assertGreaterEqual(times[8]-times[4], .19)

    def test_retry_and_daily(self):
        class Limit(Exception):
            code = 429
        gate = Gate()
        def transient():
            if gate.calls == 1:
                raise Limit("retry in 0.01s")
            return 42
        self.assertEqual(gate.generate(transient), 42)
        self.assertEqual(gate.calls, 2)
        def exhausted():
            raise Limit("RequestsPerDay")
        for _ in range(2):
            with self.assertRaises(Busy) as ctx:
                gate.generate(exhausted)
            self.assertTrue(ctx.exception.daily)
        self.assertEqual(gate.calls, 3)

    def test_same_prompt_and_no_photo_cache(self):
        def answer(*args):
            time.sleep(.25)
            return {"steps": [], "answer": "children"}
        with TestClient(app) as client, patch('main.solve_study_problem', side_effect=answer) as ai:
            def send(images):
                return client.post('/api/study/solve', json={
                    'problem':'test same prompt', 'subject':'english', 'images':images})
            with ThreadPoolExecutor(12) as pool:
                results = list(pool.map(send, [[] for _ in range(12)]))
            self.assertTrue(all(r.json()['answer']=='children' for r in results))
            self.assertEqual(send([]).status_code,200)
            self.assertEqual(ai.call_count,1)
            send(['photo'])
            send(['photo'])
            self.assertEqual(ai.call_count,3)

    def test_oversize(self):
        with TestClient(app) as client:
            r=client.post('/api/ocr',headers={'content-length':'25000001'},json={})
            self.assertEqual(r.status_code,413)
