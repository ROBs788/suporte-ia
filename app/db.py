"""Conexão com o PostgreSQL."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg

from app.config import obter_config


@contextmanager
def conexao() -> Iterator[psycopg.Connection]:
    with psycopg.connect(obter_config().database_url) as con:
        yield con


def banco_no_ar() -> bool:
    try:
        with conexao() as con:
            con.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
