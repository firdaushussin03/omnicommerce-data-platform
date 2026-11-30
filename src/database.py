from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine

from config import DatabaseConfig


def create_database_engine(
    config: DatabaseConfig,
    drivername: str,
) -> Engine:

    database_url = URL.create(
        drivername=drivername,
        username=config.username,
        password=config.password,
        host=config.host,
        port=config.port,
        database=config.database,
    )

    engine = create_engine(
        database_url,
        pool_pre_ping=True,
        echo=False,
    )

    return engine