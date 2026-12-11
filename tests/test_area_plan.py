"""Coverage and sortie budget checks for the offline area planner."""

import unittest

from pioneer_kit.area_plan import AreaRequest, plan_area
from pioneer_kit.onboard_vision import NadirCalibration


class TestAreaPlan(unittest.TestCase):
    def setUp(self):
        self.cal = NadirCalibration(100, 100, 100, 100, 50, 50, -1, 1)

    def test_four_metre_area_is_planned_in_bounded_segments(self):
        plan = plan_area(AreaRequest(4.5, 4.5, 1.0), self.cal)
        self.assertGreater(plan["distance_m"], 0)
        self.assertFalse(plan["flight_enabled"])
        self.assertEqual(plan["waypoints"][0]["fwd_m"], 0)
        self.assertEqual(plan["waypoints"][-1]["right_m"], 0)
        self.assertTrue(any(abs(p["fwd_m"]) > 1.05 for p in plan["waypoints"]))
        for a, b in zip(plan["waypoints"], plan["waypoints"][1:]):
            self.assertLessEqual(((a["fwd_m"] - b["fwd_m"]) ** 2 +
                                  (a["right_m"] - b["right_m"]) ** 2) ** 0.5, 1.001)

    def test_large_plan_that_cannot_fit_battery_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Estimated sortie"):
            plan_area(AreaRequest(20.0, 20.0, 1.0), self.cal)

    def test_nonfinite_area_is_rejected(self):
        with self.assertRaises(ValueError):
            plan_area(AreaRequest(float("nan"), 4.0, 1.0), self.cal)


if __name__ == "__main__":
    unittest.main()
