from __future__ import annotations

import os
from pathlib import Path

from app import create_app


def build_app():
    """Build the local API; SQLite analysis support stays explicitly opt-in."""
    if os.environ.get("BUGPREDICTOR_ENABLE_SQLITE_GATEWAY") != "1":
        return create_app()

    from app.sqlite_gateway import SqliteAnalysisGateway

    database_path = Path(os.environ.get("BUGPREDICTOR_DATABASE", "instance/bugpredictor.sqlite3"))
    jobs_dir = Path(os.environ.get("BUGPREDICTOR_JOBS_DIR", "instance/jobs"))
    gateway = SqliteAnalysisGateway(database_path, jobs_dir)
    return create_app({"ANALYSIS_GATEWAY": gateway})


app = build_app()


if __name__ == "__main__":
    # Local development only. Production deployment is intentionally out of scope
    # until BUG-37 hosting/security decisions are approved.
    app.run(
        host=os.environ.get("BUGPREDICTOR_HOST", "127.0.0.1"),
        port=int(os.environ.get("BUGPREDICTOR_PORT", "5000")),
        debug=False,
    )
