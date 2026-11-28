import hashlib
import json
import os
import secrets
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from pwdlib import PasswordHash
from sqlalchemy import select
from .db import get_db
from .models import LoginSession, User, Membership, Company, now

passwords = PasswordHash.recommended()
# Fail at startup if the encryption key is missing or invalid.
cipher = Fernet(os.environ['SFE_ENCRYPTION_KEY'].encode())
DUMMY_HASH = passwords.hash(secrets.token_urlsafe(32))

def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def seal(value): return cipher.encrypt(json.dumps(value).encode())
def unseal(value): return json.loads(cipher.decrypt(value)) if value else {}
def audit(db, user, action, target):
    from .models import Audit
    db.add(Audit(actor=user, action=action, target=str(target)))

def require_user(request: Request, db=Depends(get_db)):
    token = request.cookies.get('sfe_session', '')
    entry = db.get(LoginSession, digest(token)) if token else None
    user = db.get(User, entry.user_id) if entry and entry.expires > now() else None
    if not user or not user.active:
        raise HTTPException(401, 'Iniciá sesión para continuar.')
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token', ''), entry.csrf):
            raise HTTPException(403, 'Sesión no válida para esta operación. Recargá la página.')
    request.state.session = entry
    return user

def require_admin(user=Depends(require_user)):
    if user.role != 'admin': raise HTTPException(403, 'Solo administradores.')
    return user

def allowed_companies(db, user):
    if user.role == 'admin': return select(Company.id)
    return select(Membership.company_id).where(Membership.user_id == user.id)

def company_access(db, user, company_id):
    company = db.get(Company, company_id)
    if not company or (user.role != 'admin' and not db.get(Membership, (user.id, company_id))):
        raise HTTPException(404, 'Empresa no encontrada.')
    return company
