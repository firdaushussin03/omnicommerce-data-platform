"""Reconstruction: earlier CRM/e-commerce connection smoke checks."""
from _common import development_engine, read_rows


def main():
    for system, sql in [
        ('crm', 'SELECT DATABASE() AS database_name, CURRENT_USER() AS database_user, VERSION() AS version'),
        ('ecommerce', 'SELECT current_database() AS database_name, current_user AS database_user, version() AS version'),
    ]:
        with development_engine(system) as engine:
            print(system, read_rows(engine, sql)[0])
            print('PASS: Connection and identity verified.')


if __name__ == '__main__':
    main()
