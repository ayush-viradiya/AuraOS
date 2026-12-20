import unittest
from unittest.mock import patch

from actions.weather_report import weather_action


class WeatherReportTests(unittest.TestCase):
    def test_weather_action_returns_real_forecast_numbers(self):
        fake_fc = {
            "place": "New York, United States",
            "source": "MET Norway",
            "now": {
                "symbol": "clearsky_day",
                "temp_c": 21,
                "feels_c": 20,
                "humidity": 48,
                "wind_kmh": 12,
                "rain_mm_next_hour": 0,
            },
            "daily": [
                {
                    "date": "2026-12-16",
                    "symbol": "clearsky_day",
                    "min_c": 14,
                    "max_c": 22,
                    "rain_mm": 0,
                    "rain_pct": 5,
                    "sunrise": "07:12",
                    "sunset": "16:30",
                }
            ],
        }
        with patch("core.cloud.forecast_days", return_value=fake_fc):
            result = weather_action({"city": "New York", "time": "today"})

        self.assertIn("New York, United States", result)
        self.assertIn("21°C", result)
        self.assertIn("MET Norway", result)


if __name__ == "__main__":
    unittest.main()
