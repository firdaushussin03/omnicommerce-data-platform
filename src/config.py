import os

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DatabaseConfig:

    host: str
    port: int
    database: str
    username: str
    password: str = field(repr=False)


def load_crm_config(
    environ: Mapping[str, str] | None = None
) -> DatabaseConfig:

    env = os.environ if environ is None else environ

    required_variables = [
        "CRM_DB_HOST",
        "CRM_DB_PORT",
        "CRM_DB_NAME",
        "CRM_DB_USER",
        "CRM_DB_PASSWORD",
    ]

    for variable in required_variables:

        if not env.get(variable):
            raise ValueError(
                f"Missing environment variable: {variable}"
            )

    try:
        port = int(env["CRM_DB_PORT"])

    except ValueError:
        raise ValueError(
            "CRM_DB_PORT must be an integer."
        ) from None

    if not 1 <= port <= 65535:
        raise ValueError(
            "CRM_DB_PORT must be between 1 and 65535."
        )

    return DatabaseConfig(
        host=env["CRM_DB_HOST"],
        port=port,
        database=env["CRM_DB_NAME"],
        username=env["CRM_DB_USER"],
        password=env["CRM_DB_PASSWORD"],
    )