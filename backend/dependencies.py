"""What FastAPI endpoints are given: a database connection for one request."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Annotated

from fastapi import Depends

from backend.database import connect


def database() -> Iterator[sqlite3.Connection]:
    """Open the database for one request, committing only if the request succeeds."""
    with closing(connect()) as connection, connection:
        yield connection


Database = Annotated[sqlite3.Connection, Depends(database)]
