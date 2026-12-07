# ruff: noqa
import asyncio
import unittest
from app import *

class Hidden(unittest.TestCase):
    def test_solution(self):
        self.assertTrue(value([1, 2, 1]) == [1, 1])
