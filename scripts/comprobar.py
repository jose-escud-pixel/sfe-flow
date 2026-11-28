"""Tests use temporary SQLite locally or a NEW isolated PostgreSQL schema.
Never deletes rows in the operational/public schema.
"""
import os, sys, tempfile, subprocess, uuid
from pathlib import Path
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
root=Path(__file__).resolve().parent.parent
if '--child' in sys.argv:
    if os.environ.get('SFE_ISOLATED_TESTS') != os.environ.get('DATABASE_URL') or os.environ.get('SFE_TESTING') != '1':
        raise SystemExit('Ejecutá comprobar.py sin --child; se requiere una base aislada.')
    sys.path.insert(0,str(root))
    from alembic import command
    from alembic.config import Config
    command.upgrade(Config(str(root/'alembic.ini')),'head')
    import unittest
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover(str(root/'tests')))
    raise SystemExit(0 if result.wasSuccessful() else 1)
env={**os.environ,'SFE_TESTING':'1','SFE_ENCRYPTION_KEY':Fernet.generate_key().decode(),'SFE_PUBLIC_URL':'http://testserver'}
if '--postgres' in sys.argv:
    url=make_url(os.environ['DATABASE_URL'])
    if url.drivername!='postgresql+psycopg': raise SystemExit('Se requiere PostgreSQL.')
    schema='sfe_test_'+uuid.uuid4().hex
    engine=create_engine(url)
    with engine.begin() as connection: connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        query=dict(url.query)
        query['options']=f'-csearch_path={schema}'
        env['DATABASE_URL']=url.set(query=query).render_as_string(hide_password=False)
        env['SFE_ISOLATED_TESTS']=env['DATABASE_URL']
        result=subprocess.run([sys.executable,__file__,'--child'],cwd=root,env=env)
    finally:
        with engine.begin() as connection: connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()
    raise SystemExit(result.returncode)
else:
    with tempfile.TemporaryDirectory() as folder:
        env['DATABASE_URL']='sqlite:///'+str(Path(folder)/'test.sqlite')
        env['SFE_ISOLATED_TESTS']=env['DATABASE_URL']
        raise SystemExit(subprocess.run([sys.executable,__file__,'--child'],cwd=root,env=env).returncode)
