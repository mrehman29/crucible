# ruff: noqa
import unittest
from app import tally


class HiddenCross(unittest.TestCase):
    def test_rule(self):
        self.assertEqual(tally([2, 4, 6]), 12)
