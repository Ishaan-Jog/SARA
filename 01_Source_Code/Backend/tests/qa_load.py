"""Opt-in, disposable Docker QA only. Real DB connections, synthetic fixtures."""
import os
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database import engine, SessionLocal
from app.orchestration.jobs import claim_next
from app.models import User
from app.security import create_access_token
from main import app
from tests.test_backend_core import seed_official_data
from tests.test_drafts import NESTED


def wave(label, operations):
    n = len(operations)
    gate = Barrier(n, timeout=20)
    def run(fn):
        gate.wait()
        start = time.perf_counter()
        result = fn()
        return result, (time.perf_counter()-start)*1000
    with ThreadPoolExecutor(max_workers=n) as pool:
        results, ms = zip(*pool.map(run, operations))
    print(label, n, "p50/p95 ms", round(statistics.median(ms)), round(sorted(ms)[(95*n-1)//100]),
          dict(Counter(getattr(r, "status_code", "claimed") for r in results)), flush=True)
    return results


def main():
    if os.getenv("SARA_QA_DISPOSABLE") != "1" or (engine.url.host, engine.url.database, engine.url.username) != ("db","sara_test","sara_tester"):
        raise RuntimeError("Requires compose.qa.yaml on a fresh project")
    with engine.begin() as conn:
        if conn.scalar(text("SELECT count(*) FROM users")):
            raise RuntimeError("Requires fresh empty fixture")
        seed_official_data(conn)
    with SessionLocal.begin() as db:
        users = [User(username=f"qa_{i}",password_hash="no-login",role="citizen") for i in range(25)]
        admin = User(username="qa_manager",password_hash="no-login",role="admin")
        db.add_all([admin,*users])
        db.flush()
        def auth(u):
            return {"Authorization":"Bearer "+create_access_token(u.id)}
        headers = list(map(auth,users))
        staff = auth(admin)
        depts = db.scalars(text("SELECT id FROM departments ORDER BY id LIMIT 3")).all()

    with TestClient(app,raise_server_exceptions=False) as client:
        def submit(i):
            return client.post("/complaints",headers=headers[i],json=NESTED)
        ids = set()
        for n in (1,10,25):
            results = wave("create", [lambda i=i: submit(i) for i in range(n)])
            assert all(r.status_code == 201 for r in results)
            ids.update(r.json()["id"] for r in results)
        assert len(ids) == 36
        draft = client.post("/drafts",headers=headers[0],json={"payload":NESTED}).json()["id"]
        same = {**headers[0],"Idempotency-Key":str(uuid4())}
        retries = wave("draft replay",[lambda:client.post(f"/drafts/{draft}/submit",headers=same)]*10)
        assert sorted(r.status_code for r in retries) == [200]*9+[201]
        assert len({r.json()["id"] for r in retries}) == 1
        drafts = [client.post("/drafts",headers=headers[1],json={"payload":NESTED}).json()["id"]
                  for _ in range(3)]
        shared = {**headers[1], "Idempotency-Key":str(uuid4())}
        multi = wave("multi-tab", [lambda d=d: client.post(f"/drafts/{d}/submit",headers=shared)
                                   for d in drafts])
        assert sorted(r.status_code for r in multi) == [200,200,201]
        assert len({r.json()["id"] for r in multi}) == 1
        cid = min(ids)
        path = f"/complaints/{cid}"
        assert client.patch(path+"/status",headers=staff,json={"status":"In Progress"}).status_code==200
        def add():
            return client.post(path+"/tasks",headers=staff,json={"department_id":depts[0],"title":"Inspect pipe"})
        def close():
            return client.patch(path+"/status",headers=staff,json={"status":"Resolved","resolution_note":"Inspected and repaired pipe."})
        a,b = wave("task vs resolve",[add,close])
        assert (a.status_code,b.status_code) in ((201,409),(409,200))
        tid = client.post(f"/complaints/{max(ids)}/tasks",headers=staff,json={"department_id":depts[0],"title":"Check valve"}).json()["id"]
        def handoff():
            return client.post(f"/tasks/{tid}/transfer",headers=staff,json={"to_department_id":depts[1],"reason":"Road inspection"})
        transfers = wave("handoff replay",[handoff]*5)
        assert sorted(r.status_code for r in transfers)==[200]+[400]*4
        def claim():
            with SessionLocal.begin() as db:
                return claim_next(db)["id"]
        leases = wave("leases",[claim]*10)
        assert len(set(leases))==10
        with engine.begin() as conn:
            conn.execute(text("UPDATE agent_runs SET lease_until=now()-interval '1 minute', "
                              "next_attempt_at=now()-interval '1 hour' WHERE id=:job"), {"job":leases[0]})
        assert claim()==leases[0]
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM complaints")) == 38
            assert conn.scalar(text("SELECT count(*) FROM agent_runs")) == 38
            assert conn.scalar(text("SELECT count(*) FROM task_transfers")) == 1
    assert engine.pool.checkedout() == 0
    print("PASS 38 complaints / 38 jobs / 1 handoff / expired lease reclaimed / pool released")

if __name__=="__main__":
    main()
