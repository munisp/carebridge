"""Keep response work independent of the slower business scheduler."""

import logging, time
from main import db, dsn
import logistics

if __name__ == "__main__":
    while True:
        try:
            logistics.work(db, dsn, urgent=True)
        except Exception:
            logging.exception("Response queue unavailable")
        time.sleep(2)
