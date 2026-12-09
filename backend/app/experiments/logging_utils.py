"""Attempt-specific logs and concise terminal messages; parent process owns handlers."""
import logging
from datetime import datetime, timezone
from uuid import uuid4
from contextlib import contextmanager

@contextmanager
def attempt_logger(run_dir, verbose=False):
    attempt = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid4().hex[:8]
    folder = run_dir / 'logs' / 'attempts' / attempt
    folder.mkdir(parents=True, exist_ok=False)
    logger = logging.getLogger('findwise.experiments.' + attempt)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    handlers = []
    try:
        for path in (run_dir/'logs'/'pipeline.log', folder/'pipeline.log'):
            h = logging.FileHandler(path, encoding='utf-8')
            handlers.append(h)
            h.setLevel(logging.DEBUG)
            h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        h = logging.StreamHandler()
        handlers.append(h)
        h.setLevel(logging.DEBUG if verbose else logging.INFO)
        h.setFormatter(logging.Formatter('[%(levelname)s] %(message)s'))
        for h in handlers: logger.addHandler(h)
        logger.info('Attempt: %s', attempt)
        yield logger, folder
    except Exception:
        logger.exception('Attempt failed')
        raise
    finally:
        for h in handlers:
            logger.removeHandler(h)
            h.close()
