from alembic import context

from app.core.config import DATABASE_URL
from app.models import Base
from app.repositories.db import engine

options = {"target_metadata": Base.metadata, "compare_type": True}
if context.is_offline_mode():
    context.configure(url=DATABASE_URL, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine.connect() as connection:
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            context.run_migrations()

