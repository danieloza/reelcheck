"""Foreground launcher for Start.cmd. Reuse an existing local instance."""

import argparse
import socket
import webbrowser

import httpx
import uvicorn

from .main import HOST, app

URL = "http://" + HOST


class Server(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started and self.open_browser:
            webbrowser.open(URL)


def run():
    parser = argparse.ArgumentParser(description="Uruchom ReelCheck")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    host, port = HOST.split(":")
    try:
        with socket.create_connection((host, int(port)), timeout=0.5):
            pass
    except OSError:
        config = uvicorn.Config(app, host=host, port=int(port), access_log=False)
        server = Server(config)
        server.open_browser = not args.no_browser
        print(f"ReelCheck · {URL} · Ctrl+C zamyka serwer.")
        server.run()
        return
    try:
        response = httpx.get(URL + "/api/status", timeout=4, trust_env=False)
        if response.json().get("name") != "ReelCheck":
            raise ValueError
    except (httpx.HTTPError, AttributeError, ValueError):
        raise SystemExit(
            "Port 8791 jest zajęty. Zamknij aplikację, która go używa."
        ) from None
    print(f"ReelCheck już działa pod {URL}.")
    if not args.no_browser:
        webbrowser.open(URL)


if __name__ == "__main__":
    run()
