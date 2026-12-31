"""Run the gateway as its own program. The console starts this for you."""

import os
import sys
from threading import Thread

import uvicorn

from company.seed import DATA, ROOT
from gateway.audit import load_or_make_key
from gateway.policy import Policy, PolicyError
from gateway.server import create_gateway


def stop_when_console_stops() -> None:
    """The console holds the other end of our input. It closes when the console does."""
    sys.stdin.buffer.read()
    os._exit(0)


if __name__ == "__main__":
    key, code, port = (
        os.environ.get(f"SAFEOPS_{name}", "") for name in ("APP_KEY", "REVIEWER_CODE", "PORT")
    )
    if not (key and code and port):
        sys.exit("Start SafeOps with start-safeops.bat, which starts the gateway too.")
    try:
        app = create_gateway(
            key, code, DATA, Policy.load(), load_or_make_key(ROOT / ".audit-key")
        )
    except PolicyError as error:
        sys.exit(str(error))
    Thread(target=stop_when_console_stops, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=int(port), log_level="warning")
