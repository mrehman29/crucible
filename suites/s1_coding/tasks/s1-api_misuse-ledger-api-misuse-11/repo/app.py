# ruff: noqa
def rotate(values, steps):
    return values[steps:] + values[:steps]
