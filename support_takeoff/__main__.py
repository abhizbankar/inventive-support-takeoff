"""Start the app:  python -m support_takeoff  [--no-browser]"""
import json
import socket
import sys
import threading
import urllib.request
import webbrowser

import uvicorn

from . import config


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind((config.HOST, port))
            return True
        except OSError:
            return False


def _already_running(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "api/status", timeout=2) as res:
            return "app_name" in json.load(res)
    except Exception:
        return False


def main() -> None:
    port = config.PORT
    url = f"http://{config.HOST}:{port}/"
    if not _port_free(port):
        # Started twice: open the copy that is already running instead of failing.
        if _already_running(url):
            print(f"{config.APP_NAME} is already running at {url}")
            webbrowser.open(url)
            return
        port = next((p for p in range(port + 1, port + 50) if _port_free(p)), None)
        if port is None:
            sys.exit(f"No free port near {config.PORT}. Set SC_PORT to a free one.")
        url = f"http://{config.HOST}:{port}/"
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    reader = config.find_reader()
    print(f"{config.APP_NAME} running at {url}")
    print(f"Reading drawings with: {reader.name if reader else 'nothing found (install AutoCAD or DWG TrueView)'}")
    print("Keep this window open while you work. Close it to stop the tool.")
    uvicorn.run("support_takeoff.app:app", host=config.HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
