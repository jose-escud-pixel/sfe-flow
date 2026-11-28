"""Local administration. Run as the sfeflow service user with environment loaded."""
import argparse
import getpass
from sqlalchemy import select, delete
from .db import transaction
from .models import User, LoginSession
from .security import passwords, audit

parser=argparse.ArgumentParser()
parser.add_argument('command',choices=['admin','reset-password'])
args=parser.parse_args()
email=input('Correo del administrador/usuario: ').strip().lower()
if '@' not in email or '.' not in email.split('@')[-1]: raise SystemExit('Correo inválido.')
password=getpass.getpass('Nueva contraseña (mínimo 12 caracteres): ')
if len(password)<12 or len(password)>200: raise SystemExit('Usá entre 12 y 200 caracteres.')
if password!=getpass.getpass('Repetí la contraseña: '): raise SystemExit('Las contraseñas no coinciden.')
with transaction() as db:
    user=db.scalar(select(User).where(User.email==email))
    if args.command=='admin':
        if user: raise SystemExit('Ya existe ese usuario; usá reset-password para cambiar su contraseña.')
        name=input('Nombre: ').strip()
        if not 2<=len(name)<=120: raise SystemExit('Nombre inválido.')
        user=User(email=email,name=name,role='admin',active=True,password_hash=passwords.hash(password))
        db.add(user); db.flush()
    else:
        if not user: raise SystemExit('No existe ese usuario.')
        user.password_hash=passwords.hash(password)
        db.execute(delete(LoginSession).where(LoginSession.user_id==user.id))
    audit(db,'LOCAL_ADMIN',args.command,user.id)
print('Operación completada. La contraseña no se guardó en texto plano.')
