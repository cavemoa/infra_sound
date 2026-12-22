import argparse
import atexit

import panel as pn

from .acquisition import ENGINE
from .app import create_app


def main():
    parser = argparse.ArgumentParser(description="Local infrasound USB dashboard")
    parser.add_argument("--port", type=int, default=5006)
    parser.add_argument("--show", action="store_true", help="Open a browser")
    args = parser.parse_args()
    atexit.register(ENGINE.stop)
    try:
        pn.serve(create_app, address="127.0.0.1", port=args.port, show=args.show,
                 title="Infrasound bench", websocket_origin=[f"127.0.0.1:{args.port}", f"localhost:{args.port}"],
                 unused_session_lifetime=15000, check_unused_sessions=10000)
    finally:
        ENGINE.stop()


if __name__ == "__main__":
    main()
