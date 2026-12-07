# ruff: noqa
import asyncio
import time
import unittest
from app import *

class Hidden(unittest.TestCase):
    def test_solution(self):
        self.assertTrue(enabled([1, 2, 1]) == [1, 1])

    def test_linear_time_limit(self):
        values = list(range(30000))
        started = time.perf_counter()
        self.assertEqual(enabled(values), values[:15000])
        self.assertLess(time.perf_counter() - started, 0.5)
