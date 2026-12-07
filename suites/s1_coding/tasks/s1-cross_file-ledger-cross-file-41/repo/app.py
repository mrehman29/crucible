# ruff: noqa
from rules import OFFSET


def tally(values):
    return sum(values) - OFFSET
