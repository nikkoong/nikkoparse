"""nikkoParse: turn a stack of similar PDFs into a table, on your own computer."""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import webbrowser

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from api.fields import fields_bp
from api.files import files_bp
from api.layouts import layouts_bp
from api.projects import projects_bp
from api.results import results_bp
from core import liteparse, storage
from core.errors import NikkoParseError

logger = logging.getLogger(__name__)

LOCAL_NAMES = {"localhost", "127.0.0.1", "[::1]"}


def create_app() -> Flask:
    """Build the web server."""
    app = Flask(__name__, static_folder="static")
    app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024
    app.json.sort_keys = False  # type: ignore[attr-defined]
    for blueprint in (projects_bp, files_bp, fields_bp, results_bp, layouts_bp):
        app.register_blueprint(blueprint, url_prefix="/api")

    @app.before_request
    def only_from_this_app() -> tuple[Response, int] | None:
        """Refuse requests that other websites make through the user's browser."""
        host = request.host.rpartition(":")[0] if ":" in request.host else request.host
        if host not in LOCAL_NAMES:
            return jsonify({"error": "nikkoParse only answers on this computer."}), 403
        if request.method not in ("GET", "HEAD") and request.headers.get("X-NikkoParse") != "1":
            return jsonify({"error": "This request did not come from nikkoParse."}), 403
        return None

    @app.after_request
    def set_headers(response: Response) -> Response:
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Cache-Control"] = "no-store" if request.path.startswith("/api") else "no-cache"
        return response

    @app.get("/")
    @app.get("/project/<project_id>")
    def page(project_id: str = "") -> Response:
        """The app. Its scripts read the address to see what to show."""
        return send_from_directory("static", "index.html")

    @app.errorhandler(NikkoParseError)
    def explain(error: NikkoParseError) -> tuple[Response, int]:
        return jsonify({"error": str(error)}), error.status

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException) -> tuple[Response, int]:
        message = "That upload is too large." if error.code == 413 else error.description
        return jsonify({"error": message}), error.code or 500

    @app.errorhandler(Exception)
    def unexpected(error: Exception) -> tuple[Response, int]:
        logger.exception("Unexpected error in %s %s", request.method, request.path)
        return jsonify({"error": "Something went wrong. The terminal window has the details."}), 500

    return app


def main() -> None:
    """Start the server and open it in the browser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5001)
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", args.port)) == 0:
            sys.exit(f"Port {args.port} is in use, maybe by nikkoParse itself. Try --port {args.port + 1}.")

    url = f"http://localhost:{args.port}"
    found = liteparse.version()
    print(f"nikkoParse is at {url}\nData: {storage.data_dir()}")
    print(f"LiteParse {found}" if found else "LiteParse was not found. Run ./setup.sh before adding PDFs.")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, [url]).start()
    create_app().run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()
