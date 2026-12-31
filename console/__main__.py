"""Start the console and the gateway: python -m console"""

import socket
import sys
import webbrowser
from threading import Timer

import uvicorn
from dotenv import load_dotenv

from company.seed import needs_seeding, seed
from console.gateway_link import GatewayDown, start_gateway
from console.server import SCREEN, create_app

HOST, PORT = "127.0.0.1", 8000
ADDRESS = f"http://{HOST}:{PORT}"


def already_in_use() -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex((HOST, PORT)) == 0


if __name__ == "__main__":
    if not SCREEN.exists():
        sys.exit("The screen is not built yet. Double-click start-safeops.bat, which builds it.")
    if already_in_use():
        sys.exit(f"Something is already running at {ADDRESS}. If it is SafeOps, just open that page.")
    load_dotenv()
    if needs_seeding():
        seed()
    try:
        gateway, program, code = start_gateway()
    except GatewayDown as error:
        sys.exit(str(error))
    if "--no-browser" not in sys.argv:
        Timer(1.0, webbrowser.open, [ADDRESS]).start()
    print(f"SafeOps is running at {ADDRESS}")
    print(f"The gateway is a separate program at {gateway.http.base_url}")
    print(f"Reviewer code, needed to approve held requests: {code}")
    print("Keep this window open. Close it to stop both.", flush=True)
    try:
        uvicorn.run(create_app(gateway), host=HOST, port=PORT, log_level="warning")
    finally:
        program.terminate()
