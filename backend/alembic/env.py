from sqlalchemy import create_engine

from alembic import context
from app.db import connect

engine = create_engine("sqlite://", creator=connect)
with engine.begin() as connection:
    context.configure(connection=connection)
    context.run_migrations()
engine.dispose()
