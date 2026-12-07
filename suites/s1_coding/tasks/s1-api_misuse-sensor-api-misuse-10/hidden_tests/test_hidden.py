# ruff: noqa
import asyncio
import time
import unittest
from app import *

class Hidden(unittest.TestCase):
    def test_solution(self):
        self.assertTrue(average([2, 4]) == 3)
