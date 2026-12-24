import unittest
from gate import Policy, evaluate

def window(**kwargs):
    return {"requests":200, "errors":1, "p95_ms":200, "ready":True, **kwargs}

class GateTests(unittest.TestCase):
    def test_promote(self):
        self.assertEqual(evaluate([window()] * 3)["decision"], "PROMOTE")
    def test_hold(self):
        self.assertEqual(evaluate([window()])["decision"], "HOLD")
    def test_error_rollback(self):
        self.assertEqual(evaluate([window(errors=20)])["reason"], "error_rate")
    def test_latency_rollback(self):
        self.assertEqual(evaluate([window(p95_ms=400)])["reason"], "latency")
    def test_no_traffic_no_promote(self):
        self.assertEqual(evaluate([window(requests=0, errors=0)] * 6)["decision"], "ROLLBACK")
    def test_readiness_failure(self):
        self.assertEqual(evaluate([window(ready=False)])["reason"], "not_ready")
    def test_streak_reset(self):
        samples = [window(),window(),window(requests=10,errors=0),window(),window()]
        self.assertEqual(evaluate(samples)["decision"], "HOLD")
    def test_invalid_data(self):
        self.assertEqual(evaluate([window(errors=-1)])["reason"], "invalid telemetry")
    def test_custom_policy(self):
        self.assertEqual(evaluate([window()], Policy(consecutive_healthy=1))["decision"], "PROMOTE")
    def test_invalid_policy(self):
        with self.assertRaises(ValueError): evaluate([], Policy(max_windows=0))

if __name__ == "__main__":
    unittest.main()
