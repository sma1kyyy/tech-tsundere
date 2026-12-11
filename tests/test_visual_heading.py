import math
import unittest

import cv2
import numpy as np

from pioneer_kit.visual_heading import HeadingTracker, measure_opt_turn


class VisualHeadingTests(unittest.TestCase):
    def test_rotation_is_measured_despite_translation(self):
        rng = np.random.default_rng(42)
        image = np.zeros((600, 800), np.uint8)
        for _ in range(300):
            x, y = rng.integers(30, 770), rng.integers(30, 570)
            cv2.circle(image, (int(x), int(y)), 3, 255, -1)
        transform = cv2.getRotationMatrix2D((400, 300), -8, 1.0)
        transform[:, 2] += [35, -20]
        moved = cv2.warpAffine(image, transform, (800, 600))
        turn = measure_opt_turn(image, moved)
        self.assertIsNotNone(turn)
        self.assertAlmostEqual(turn.degrees, 8, delta=1.5)
        self.assertGreater(turn.inliers, 80)

    def test_blank_frame_cannot_validate_heading(self):
        self.assertIsNone(measure_opt_turn(np.zeros((400, 400), np.uint8), np.zeros((400, 400), np.uint8)))

    def test_gyro_continues_after_command_and_missing_sample_invalidates(self):
        tracker = HeadingTracker()
        tracker.observe_gyro(0.0, 0.0)
        tracker.observe_gyro(math.pi / 4, 0.1)
        tracker.observe_gyro(math.pi / 4, 0.2)
        self.assertAlmostEqual(tracker.yaw_deg, 9.0, delta=0.1)
        tracker.observe_gyro(0.0, 1.0)
        self.assertFalse(tracker.healthy)


if __name__ == "__main__":
    unittest.main()
