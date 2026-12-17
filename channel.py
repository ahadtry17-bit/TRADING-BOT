"""Web chat channel: the bot talks to you on the dashboard and asks permission there."""
import threading
import time
from collections import deque

YES = {"haan", "han", "ha", "yes", "y", "ok", "kar do", "karo"}
NO = {"nahi", "nahin", "no", "n", "ruko"}


class WebChannel:
    enabled = True

    def __init__(self):
        self.messages = deque(maxlen=200)     # (id, epoch_seconds, who, text)
        self.total = 0
        self.pending = None                   # dict(q, deadline)
        self._ev = None
        self._answer = None
        self.lock = threading.Lock()

    def _add(self, who, text):
        with self.lock:
            self.total += 1
            self.messages.append((self.total, round(time.time(), 1), who, text))

    def send(self, text):
        self._add("ClaudeBot", text)

    def user(self, text):
        self._add("Boss", text)

    def ask(self, question, timeout):
        """True = haan, False = nahi, None = no answer in time (trade is cancelled)."""
        ev = threading.Event()
        with self.lock:
            self._answer, self._ev = None, ev
            self.pending = dict(q=question, deadline=time.time() + timeout)
        self._add("ClaudeBot", "Boss, permission do? " + question)
        ev.wait(timeout)
        with self.lock:
            ans = self._answer
            self._ev, self.pending = None, None
        return ans

    def answer(self, yes):
        with self.lock:
            if self._ev is None:
                return False
            self._answer = bool(yes)
            self._ev.set()
            return True

    def start(self, on_text):   # kept for interface symmetry
        pass
