import os
from contextlib import contextmanager
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

class Base(DeclarativeBase):
    pass

url = os.environ['DATABASE_URL']
if not url.startswith('postgresql+psycopg://') and os.getenv('SFE_TESTING') != '1':
    raise RuntimeError('Se requiere PostgreSQL con psycopg.')
engine = create_engine(url, pool_pre_ping=True, **({'connect_args': {'check_same_thread': False}} if url.startswith('sqlite') else {}))
if url.startswith('sqlite'):
    @event.listens_for(engine, 'connect')
    def sqlite_fk(dbapi, _):
        dbapi.execute('PRAGMA foreign_keys=ON')
Session = sessionmaker(engine, expire_on_commit=False)

@contextmanager
def transaction():
    with Session.begin() as session:
        yield session

def get_db():
    with Session() as session:
        yield session
