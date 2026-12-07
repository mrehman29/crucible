# ruff: noqa
import asyncio
import time
import unittest
from app import *

class Hidden(unittest.TestCase):
    def test_solution(self):
        self.assertTrue(rotate([1, 2, 3], 1) == [3, 1, 2])
