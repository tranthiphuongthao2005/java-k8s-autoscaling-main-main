import json
import unittest
from unittest.mock import patch

from forecast import forecast_rate


class ForecastRateTest(unittest.TestCase):
    @patch.dict("os.environ", {"LAB_FORECAST_TRACE":"1"})
    def test_full_precision_and_origin(self):
        with patch("builtins.print") as emit:
            output = forecast_rate([(1000, 2), (1010.123, 3.123456)], 10)
        line = emit.call_args.args[0]
        self.assertTrue(line.startswith("LAB_FORECAST "))
        point = json.loads(line.split(" ",1)[1])
        self.assertEqual(point["origin_ms"],1010123)
        self.assertEqual(point["predicted"],output[1])
        self.assertEqual(point["horizon_s"],10)

    @patch.dict("os.environ", {"FORECAST_SAMPLES": "2"})
    def test_configured_window(self):
        self.assertEqual(forecast_rate([(0, 40), (10, 2), (20, 4)], 10), (4, 6))

    def test_projects_rising_rate_into_horizon(self):
        current, predicted = forecast_rate(
            [(0, 2), (10, 4), (20, 6)],
            horizon_seconds=30,
        )

        self.assertEqual(current, 6)
        self.assertEqual(predicted, 12)

    def test_does_not_increase_a_steady_rate(self):
        self.assertEqual(
            forecast_rate([(0, 5), (10, 5), (20, 5)], horizon_seconds=30),
            (5, 5),
        )

    def test_rejects_an_empty_history(self):
        with self.assertRaises(ValueError):
            forecast_rate([], horizon_seconds=30)


if __name__ == "__main__":
    unittest.main()
