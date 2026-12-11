import unittest

from pioneer_kit.coverage_planner import SparseCoverageMap
from pioneer_kit.autonomy_policy import Sensors, decide


class CoveragePlannerTests(unittest.TestCase):
    def test_map_expands_from_observations_without_fixed_grid(self):
        grid = SparseCoverageMap(resolution_m=0.25, max_radius_m=5.0)
        grid.observe_ray((0, 0), (2.0, 0), hit=True)
        self.assertIn(grid.cell(1.0, 0), grid.free)
        self.assertIn(grid.cell(2.0, 0), grid.occupied)
        self.assertNotIn(grid.cell(2.0, 0), grid.free)
        self.assertNotIn(grid.cell(3.0, 0), grid.free)

    def test_frontier_stays_in_confirmed_free_cells_and_faces_unknown(self):
        grid = SparseCoverageMap(resolution_m=0.25, max_radius_m=5.0)
        grid.observe_ray((0, 0), (1.0, 0), hit=False)
        plan = grid.next_frontier(0, 0, localization_sigma_m=0.1)
        self.assertIsNotNone(plan)
        self.assertIn(grid.cell(plan.target_x_m, plan.target_y_m), grid.free)
        self.assertNotIn(grid.cell(plan.look_x_m, plan.look_y_m), grid.free)
        self.assertEqual(plan.path[0], (0, 0))

    def test_uncertain_localization_stops_planning(self):
        grid = SparseCoverageMap()
        self.assertIsNone(grid.next_frontier(0, 0, localization_sigma_m=0.5))

    def test_policy_scans_unknown_and_holds_when_heading_is_lost(self):
        grid = SparseCoverageMap()
        good = Sensors(0, 0, 0, 0.1, True, True, 0.1, 0.1, 8.0, 7.6)
        self.assertEqual(decide(grid, good).action, "TURN")
        bad = Sensors(0, 0, 0, 0.1, False, True, 0.1, 0.1, 8.0, 7.6)
        self.assertEqual(decide(grid, bad).action, "HOLD")

    def test_policy_returns_on_reserve_through_known_space(self):
        grid = SparseCoverageMap()
        grid.observe_ray((0, 0), (1.0, 0), hit=False)
        low = Sensors(1.0, 0, 0, 0.1, True, True, 0.1, 0.1, 7.55, 7.6)
        decision = decide(grid, low)
        self.assertEqual(decision.action, "RETURN")
        self.assertLess(decision.x_m, 1.0)


if __name__ == "__main__":
    unittest.main()
