# ruff: noqa
def enabled(values):
    allowed = values[:len(values)//2]
    return [value for value in values if value in allowed]
