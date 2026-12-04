from __future__ import annotations

import os

from app import create_app

app = create_app()


if __name__ == "__main__":
    # Local development only. Production deployment is intentionally out of scope
    # until BUG-37 is planned and hosting/security decisions are approved.
    app.run(
        host=os.environ.get("BUGPREDICTOR_HOST", "127.0.0.1"),
        port=int(os.environ.get("BUGPREDICTOR_PORT", "5000")),
        debug=False,
    )
