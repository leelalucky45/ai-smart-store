from typing import Annotated

from fastapi import Depends
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings

# Opening a connection is slow, so the pool keeps a few open and reuses them.
# main.py opens the pool when the app starts and closes it when the app stops.
pool = ConnectionPool(
    settings.database_url,
    min_size=1,
    max_size=5,
    timeout=10,
    open=False,
    check=ConnectionPool.check_connection,
    kwargs={"row_factory": dict_row},
)


def get_db():
    """Lend a connection to one request. Saves on success, undoes on error."""
    with pool.connection() as conn:
        yield conn


# scope="function" saves changes before the response is sent, so a client that
# gets "created" can immediately read the new row.
Database = Annotated[Connection, Depends(get_db, scope="function")]
