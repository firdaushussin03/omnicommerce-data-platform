import pytest

from config import load_crm_config


@pytest.fixture
def crm_environment():

    return {
        "CRM_DB_HOST": "127.0.0.1",
        "CRM_DB_PORT": "3307",
        "CRM_DB_NAME": "test_crm",
        "CRM_DB_USER": "test_user",
        "CRM_DB_PASSWORD": "test_password",
    }


def test_load_crm_config(crm_environment):

    config = load_crm_config(crm_environment)

    assert config.host == "127.0.0.1"
    assert config.port == 3307
    assert config.database == "test_crm"
    assert config.username == "test_user"
    assert config.password == "test_password"

    assert "test_password" not in repr(config)


def test_missing_password(crm_environment):

    del crm_environment["CRM_DB_PASSWORD"]

    with pytest.raises(
        ValueError,
        match="Missing environment variable: CRM_DB_PASSWORD"
    ):
        load_crm_config(crm_environment)


@pytest.mark.parametrize(
    "invalid_port",
    ["abc", "0", "65536"]
)
def test_invalid_database_port(
    crm_environment,
    invalid_port
):

    crm_environment["CRM_DB_PORT"] = invalid_port

    with pytest.raises(ValueError, match="CRM_DB_PORT"):
        load_crm_config(crm_environment)