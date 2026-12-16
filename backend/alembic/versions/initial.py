from alembic import op
from app.db import SQL

revision = "0001"
down_revision = None


def upgrade():
    op.get_bind().connection.driver_connection.executescript(SQL)
