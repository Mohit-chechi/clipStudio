from pathlib import Path

from sqlalchemy import create_engine

from app.db import init_db


def test_old_database_gets_new_columns(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE videos (id VARCHAR PRIMARY KEY)")
        conn.exec_driver_sql("CREATE TABLE jobs (id VARCHAR PRIMARY KEY)")
    init_db(engine)
    init_db(engine)  # safe to run twice
    with engine.connect() as conn:
        for table, column in (("videos", "language"), ("jobs", "post_id")):
            names = [r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")]
            assert column in names
    engine.dispose()
