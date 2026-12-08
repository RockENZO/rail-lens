"""Run browser acceptance against an isolated PostgreSQL schema."""

import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

DEFAULT = "postgresql://rail:rail-local@127.0.0.1:55432/rail"


def main():
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file():
        raise SystemExit("Usage: uv run --locked python scripts/test-workbench-browser.py /path/to/tmp116.pdf")
    namespace = "rail_e2e_" + uuid4().hex
    base = os.environ.get("RAIL_LENS_DATABASE_URL", DEFAULT)
    with psycopg.connect(base, autocommit=True) as db:
        db.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(namespace)))
        try:
            result = subprocess.run(["npm", "test", "--prefix", "ui"], env={
                **os.environ,
                "RAIL_LENS_TEST_DATABASE_URL": make_conninfo(base, options=f"-csearch_path={namespace},public"),
                "TMP116_PDF": str(Path(sys.argv[1]).resolve()),
            }, check=False)
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(namespace)))
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
