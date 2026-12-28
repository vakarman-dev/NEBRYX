"""One visible operation per window. Workers never touch Qt objects."""
from queue import Empty, SimpleQueue
from threading import BoundedSemaphore, Thread

from PySide6.QtCore import QObject, QTimer


class Jobs(QObject):
    def __init__(self, parent, finished):
        super().__init__(parent)
        self.finished = finished
        self.job = None
        self.writing = False
        self.slots = BoundedSemaphore(4)
        self.poll = QTimer(self)
        self.poll.setInterval(30)
        self.poll.timeout.connect(self._receive)
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(lambda: self._end(None, TimeoutError()))

    def start(self, work, done, write=False):
        if self.writing:
            return
        self.cancel()
        results = SimpleQueue()
        self.job = work, done, results
        self.writing = write
        slots = self.slots

        def run():
            try:
                results.put((work(), None))
            except Exception as error:
                results.put((None, error))
            finally:
                slots.release()

        if slots.acquire(blocking=False):
            Thread(target=run, daemon=True).start()
        else:
            results.put((None, TimeoutError()))
        self.poll.start()
        if not write:
            self.deadline.start(90_000)

    def _receive(self):
        if not self.job:
            return
        try:
            result = self.job[2].get_nowait()
        except Empty:
            return
        self._end(*result)

    def _end(self, value, error):
        if self.job:
            work, done, _ = self.job
            writing = self.writing
            self.writing = False
            self.cancel()
            self.finished(work, done, value, error, writing)

    def cancel(self):
        # Discard stale results immediately. Backend queries have independent
        # timeouts. Never signal a running package transaction.
        if not self.writing:
            self.poll.stop()
            self.deadline.stop()
            self.job = None
