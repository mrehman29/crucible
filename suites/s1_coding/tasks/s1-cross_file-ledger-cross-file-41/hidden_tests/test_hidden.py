# ruff: noqa
import asyncio
import unittest
from app import *

class Hidden(unittest.TestCase):
    def test_solution(self):
        self.assertTrue(kind(2) == 2)
