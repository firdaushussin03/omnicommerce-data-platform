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


def _load_database_config(
    prefix: str,
    environ: Mapping[str, str] | None = None,
) -> DatabaseConfig:

    env = os.environ if environ is None else environ

    required_variables = [
        f"{prefix}_HOST",
        f"{prefix}_PORT",
        f"{prefix}_NAME",
        f"{prefix}_USER",
        f"{prefix}_PASSWORD",
    ]

    for variable in required_variables:

        if not env.get(variable):
            raise ValueError(
                f"Missing environment variable: {variable}"
            )

    port_variable = f"{prefix}_PORT"

    try:

        port = int(env[port_variable])

    except ValueError:

        raise ValueError(
            f"{port_variable} must be an integer."
        ) from None

    if not 1 <= port <= 65535:

        raise ValueError(
            f"{port_variable} must be between 1 and 65535."
        )

    return DatabaseConfig(
        host=env[f"{prefix}_HOST"],
        port=port,
        database=env[f"{prefix}_NAME"],
        username=env[f"{prefix}_USER"],
        password=env[f"{prefix}_PASSWORD"],
    )


def load_crm_config(
    environ: Mapping[str, str] | None = None,
) -> DatabaseConfig:

    return _load_database_config(
        prefix="CRM_DB",
        environ=environ,
    )


def load_ecommerce_config(
    environ: Mapping[str, str] | None = None,
) -> DatabaseConfig:

    return _load_database_config(
        prefix="ECOMMERCE_DB",
        environ=environ,
    )