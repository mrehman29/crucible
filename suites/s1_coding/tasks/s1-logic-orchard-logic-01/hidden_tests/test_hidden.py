# ruff: noqa
import asyncio
import time
import unittest
from app import *

class Hidden(unittest.TestCase):
    def test_solution(self):
        self.assertTrue(median([1, 2, 3, 4]) == 2.5)
