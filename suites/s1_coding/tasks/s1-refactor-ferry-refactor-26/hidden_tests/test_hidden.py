# ruff: noqa
import asyncio
import time
import unittest
from app import *

class Hidden(unittest.TestCase):
    def test_solution(self):
        self.assertTrue(active([{'active': True}]) == [{'active': True}])
