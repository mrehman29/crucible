# ruff: noqa
import queue
def queue_items(values):
    q=queue.Queue()
    for v in values: q.put(v)
    return [q.get() for _ in range(q.qsize()-1)]
