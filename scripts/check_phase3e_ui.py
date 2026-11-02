"""Bounded local-server UI smoke test using a real saved isolated review material."""

import argparse
import contextlib
import io
import os
import subprocess
import threading
from pathlib import Path
from unittest.mock import patch

from werkzeug.serving import make_server
from test_phase3e_review import ReviewPolicy
from test_daily_fresh_generation import app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--node", type=Path, required=True)
    parser.add_argument("--node-modules", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    case = ReviewPolicy("test_02_complete_scan_uses_real_saved_review")
    case.setUp()
    server = None
    try:
        with patch.object(app, "migrations_allowed_now", return_value=True):
            app.ensure_settings_store()
        case.saved_history()
        case.exhaust_n5_verbs()
        result, _, _ = case.run_day()
        case.assert_saved(result, 1)
        server = make_server("127.0.0.1", 0, app.app, threaded=True)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        env = {**os.environ, "CODEX_NODE_MODULES": str(args.node_modules)}
        subprocess.run([str(args.node), str(Path(__file__).with_suffix('.cjs')),
                        f"http://127.0.0.1:{server.server_port}/?material_key={result['material_key']}", str(args.output)],
                       env=env, check=True, timeout=120)
    finally:
        if server:
            server.shutdown()
            server.server_close()
        case.doCleanups()
    print("Isolated desktop/mobile review marker screenshots verified; local server stopped.")
