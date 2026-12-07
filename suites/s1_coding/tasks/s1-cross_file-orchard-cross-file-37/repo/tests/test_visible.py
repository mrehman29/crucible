# ruff: noqa
import unittest
from app import tally


class Visible(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(tally([]), -1)
