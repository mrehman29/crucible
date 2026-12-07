# ruff: noqa
def clamp(value, low, high):
    return min(max(value, high), low)
