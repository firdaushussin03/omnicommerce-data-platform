import pytest

from config import (
    DatabaseConfig,
    load_ecommerce_config,
)


@pytest.fixture
def ecommerce_environment():

    return {
        "ECOMMERCE_DB_HOST": "127.0.0.1",
        "ECOMMERCE_DB_PORT": "5439",
        "ECOMMERCE_DB_NAME": "omnicommerce_ecommerce",
        "ECOMMERCE_DB_USER": "ecommerce_user",
        "ECOMMERCE_DB_PASSWORD": "test_password",
    }


def test_load_ecommerce_config(ecommerce_environment):

    config = load_ecommerce_config(
        ecommerce_environment
    )

    assert isinstance(config, DatabaseConfig)

    assert config.host == "127.0.0.1"
    assert config.port == 5439
    assert config.database == "omnicommerce_ecommerce"
    assert config.username == "ecommerce_user"
    assert config.password == "test_password"


@pytest.mark.parametrize(
    "variable",
    [
        "ECOMMERCE_DB_HOST",
        "ECOMMERCE_DB_PORT",
        "ECOMMERCE_DB_NAME",
        "ECOMMERCE_DB_USER",
        "ECOMMERCE_DB_PASSWORD",
    ],
)
def test_missing_environment_variable(
    ecommerce_environment,
    variable,
):

    del ecommerce_environment[variable]

    with pytest.raises(
        ValueError,
        match=f"Missing environment variable: {variable}",
    ):

        load_ecommerce_config(ecommerce_environment)


@pytest.mark.parametrize(
    "invalid_port",
    ["abc", "0", "-1", "65536"],
)
def test_invalid_ecommerce_port(
    ecommerce_environment,
    invalid_port,
):

    ecommerce_environment["ECOMMERCE_DB_PORT"] = (
        invalid_port
    )

    with pytest.raises(
        ValueError,
        match="ECOMMERCE_DB_PORT",
    ):

        load_ecommerce_config(ecommerce_environment)


def test_password_hidden_from_representation(
    ecommerce_environment,
):

    config = load_ecommerce_config(
        ecommerce_environment
    )

    assert "test_password" not in repr(config)