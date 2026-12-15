"""Create the PostgreSQL database named in the settings, using the existing DB user.

    python manage.py create_database          # then: python manage.py migrate

The user and password come from DB_USER / DB_PASS (an account that already exists on the
server); only the database itself (DB_NAME) is created if it is missing. Tables are created
afterwards by `migrate`. Nothing is needed for SQLite.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Create the configured PostgreSQL database (DB_NAME) with the existing DB_USER, if it does not exist'

    def handle(self, *args, **options):
        db = settings.DATABASES['default']
        if 'postgresql' not in db['ENGINE']:
            self.stdout.write(f'{db["ENGINE"]}: nothing to create (SQLite creates its file on `migrate`).')
            return
        try:
            import psycopg
            from psycopg import sql
        except ImportError:
            raise CommandError('psycopg is not installed: pip install -r requirements-deploy.txt') from None

        name = db['NAME']
        params = {
            'host': db.get('HOST') or '127.0.0.1',
            'port': db.get('PORT') or 5432,
            'user': db.get('USER'),
            'password': db.get('PASSWORD'),
            'dbname': 'postgres',  # maintenance database every server has
            'connect_timeout': 10,
        }
        try:
            with psycopg.connect(**params, autocommit=True) as conn:
                exists = conn.execute('SELECT 1 FROM pg_database WHERE datname = %s', [name]).fetchone()
                if exists:
                    self.stdout.write(self.style.SUCCESS(f'Database "{name}" already exists — run `migrate`.'))
                    return
                conn.execute(
                    sql.SQL('CREATE DATABASE {} ENCODING {}').format(sql.Identifier(name), sql.Literal('UTF8'))
                )
        except psycopg.errors.InsufficientPrivilege:
            raise CommandError(
                f'User "{params["user"]}" may not create databases. Ask the DBA once: '
                f'CREATE DATABASE {name} OWNER {params["user"]};  (or ALTER USER {params["user"]} CREATEDB;)'
            ) from None
        except psycopg.OperationalError as exc:
            raise CommandError(f'Cannot connect to PostgreSQL at {params["host"]}:{params["port"]} as '
                               f'"{params["user"]}": {str(exc).strip()}') from None  # fmt: skip
        self.stdout.write(
            self.style.SUCCESS(f'Created database "{name}" (owner {params["user"]}). Now run `migrate`.')
        )
