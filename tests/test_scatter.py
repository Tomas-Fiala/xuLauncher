import unittest

from xulauncher.scatter import arrange, neighbor


class ScatterTests(unittest.TestCase):
    def test_spacing_and_stability(self):
        for width, height in [(720, 1142), (1840, 942), (1200, 662), (300, 450)]:
            for count in range(1, 45):
                windows = [(i, i * 41, i * 13, 400 + i * 38, 720) for i in range(count)]
                cards = arrange(windows, width, height)
                self.assertEqual(len(cards), count)
                self.assertEqual(cards, arrange(windows[::-1], width, height)[::-1])
                for i, (x, y, w, h) in enumerate(cards):
                    self.assertGreaterEqual(min(x, y), 0)
                    self.assertLessEqual(x + w, width)
                    if count <= (width // 210) * (height // 184):
                        self.assertLessEqual(y + h, height)
                    for u, v, a, b in cards[:i]:
                        self.assertTrue(x + w <= u or u + a <= x or y + h <= v or v + b <= y)

    def test_arrows(self):
        cards = [(350, 240, 200, 150), (350, 10, 200, 160), (10, 230, 250, 150)]
        self.assertEqual(neighbor(cards, 0, 0, -1), 1)
        self.assertEqual(neighbor(cards, 0, -1, 0), 2)
        self.assertEqual(neighbor(cards, 0, 1, 0), 0)
