# ruff: noqa
import threading
def thread_total(values):
    total=0
    def add(v):
        nonlocal total
        total += v
    ts=[threading.Thread(target=add,args=(v,)) for v in values]
    [t.start() for t in ts]; [t.join() for t in ts]
    return total - 1
