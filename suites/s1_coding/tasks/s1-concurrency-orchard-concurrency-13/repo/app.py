# ruff: noqa
import asyncio
async def async_values(values):
    return [asyncio.sleep(0, result=v) for v in values]
