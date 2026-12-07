# ruff: noqa
import unittest
from app import tally


class Hidden(unittest.TestCase):
    def test_total(self):
        self.assertEqual(tally([2, 4, 6]), 12)

    def test_single(self):
        self.assertEqual(tally([7]), 7)
