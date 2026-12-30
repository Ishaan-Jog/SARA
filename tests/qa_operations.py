"""Follow the disposable load run with operational checks. Never use live embeddings."""
import os
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from sqlalchemy import text

from app.ai.history_index import index_history, EmbeddingConfig
from app.database import engine


class Offline:
    def __init__(self):
        self.embeddings = self
        self.attempt = 0

    def create(self, *, input, dimensions, **kwargs):
        self.attempt += 1
        if self.attempt == 2:
            raise InterruptedError("simulate interruption between batches")
        return SimpleNamespace(data=[SimpleNamespace(index=i,embedding=[1.0]+[0.0]*(dimensions-1))
                                     for i in range(len(input))])


def main():
    if os.getenv("SARA_QA_DISPOSABLE") != "1" or (engine.url.host, engine.url.database, engine.url.username) != ("db","sara_test","sara_tester"):
        raise RuntimeError("Only use after disposable QA load")
    with engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM complaints"))==38
        assert not db.scalar(text("SELECT has_database_privilege(current_user,'sara','CONNECT')"))
        for table in ("security_events","audit_logs","ai_audit_events","intake_reports","policy_version_log","complaint_policy_history","task_transfers"):
            assert db.execute(text(
                "SELECT has_table_privilege(current_user,:t,'UPDATE'),has_table_privilege(current_user,:t,'DELETE')"),
                {"t":table}).one()==(False,False),table
        assert db.scalar(text("SELECT has_column_privilege(current_user,'intake_reports','complaint_id','UPDATE')"))
        print("audit checks passed")
    def run(module,*args):
        return subprocess.run([sys.executable,"-m",module,*args],capture_output=True,
                              input=secrets.token_hex(16)+"\n",text=True,timeout=45).returncode
    assert run("app.create_staff","qa_staff","officer")!=0
    assert run("app.create_staff","qa_staff","admin")==0
    assert run("app.create_staff","qa_staff","admin")!=0
    with TemporaryDirectory() as directory:
        for _ in range(2):
            for name in ("make_policy_samples","make_evidence_samples"):
                assert run("scripts."+name,directory)==0
        assert len(list(Path(directory).glob("*.jpg")))==5
        assert len(list(Path(directory).rglob("*.csv")))>=8
    print("staff and CLI fixtures OK")
    client = Offline()
    try:
        index_history(client, EmbeddingConfig())
    except InterruptedError:
        print("index interrupted")
    else:
        raise AssertionError("Expected a second batch")
    assert index_history(client, EmbeddingConfig())>0
    assert index_history(client, EmbeddingConfig())==0
    print("index resumed and repeat skipped")


if __name__=="__main__":
    main()
