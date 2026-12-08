import unittest

from forecast import forecast_rate


class ForecastRateTest(unittest.TestCase):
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
