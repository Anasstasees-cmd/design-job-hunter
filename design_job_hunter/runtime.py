import fcntl
from contextlib import contextmanager
from .config import ROOT


@contextmanager
def single_instance():
    with (ROOT / '.runtime.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Бот или настройка уже запущены. Сначала остановите их.') from None
        yield
