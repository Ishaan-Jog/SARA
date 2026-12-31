"""Line protocol for the Chrome integration test. No listening port or real API."""
import base64
import json
import os
import sys
from contextlib import contextmanager, redirect_stdout

from sqlalchemy import text

from app.database import engine
from tests.test_api import test_env
from tests.test_backend_core import seed_official_data


def bridge():
    url = engine.url
    if (url.host, url.database, url.username) != ("db", "sara_test", "sara_tester"):
        raise RuntimeError("Requires the isolated Docker tests service")
    if os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("Offline QA only")
    out = sys.stdout
    with redirect_stdout(sys.stderr), contextmanager(test_env.__wrapped__)() as (client, db):
        seed_official_data(db)
        for line in sys.stdin:
            req = json.loads(line)
            if req.get("check"):
                rows = db.execute(text("""
                    SELECT c.id, c.locality, c.taluka, c.description, c.pincode, c.urgency, u.role, d.status
                    FROM complaints c JOIN users u ON u.id=c.citizen_id
                    JOIN complaint_drafts d ON d.complaint_id=c.id
                    WHERE u.username='qa_browser'
                    ORDER BY c.id
                """)).mappings()
                reply = [dict(row) for row in rows]
            else:
                path = req["path"]
                if not path.startswith("/") or path.startswith("//"):
                    raise ValueError("Only relative API paths")
                response = client.request(req["method"], path, headers=req["headers"], content=base64.b64decode(req["body64"]) if "body64" in req else req["body"])
                reply = {"status": response.status_code, "json": response.json()}
            print("SARA_QA=" + json.dumps(reply), file=out, flush=True)


if __name__ == "__main__":
    bridge()
