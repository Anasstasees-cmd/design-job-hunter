#!/usr/bin/env python3
import asyncio
import logging
import os
import sys
from design_job_hunter.runtime import single_instance
from design_job_hunter.app import run

if __name__ == '__main__':
    os.umask(0o077)
    logging.basicConfig(level=logging.WARNING, format='%(asctime)s %(levelname)s %(message)s')
    logging.getLogger('hunter').setLevel(logging.INFO)
    try:
        with single_instance():
            asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        # Do not log request objects, credentials or message contents.
        message = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__
        logging.error('Запуск остановлен: %s', message)
        sys.exit(1)
