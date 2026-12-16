import time

from . import ths


class Router:
    def __init__(self):
        self.state = "PRIMARY_THS"
        self.failures = self.probe = self.retry = 0
        self.down = None
        self.notified = False

    def fetch(self, codes, notify, clock=time.monotonic):
        t = clock()
        if self.down is not None and t - self.down > 300 and not self.notified:
            notify()
            self.notified = True
        if t < self.retry:
            return {}
        if self.state != "FALLBACK_AKSHARE" or t >= self.probe:
            try:
                result = ths.snapshot(codes)
                if not result:
                    raise ValueError
                self.__init__()
                return result
            except Exception:
                self.failures += 1
                if self.failures < 2:
                    return {}
                self.probe = t + 600
        try:
            result = ths.eastmoney(codes)
            if not result:
                raise ValueError
            self.state = "FALLBACK_AKSHARE"
            self.down = None
            self.notified = False
            return result
        except Exception:
            self.state = "BOTH_DOWN"
            if self.down is None:
                self.down = t
            self.retry = t + 120
            return {}
