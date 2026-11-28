import json
import os
import secrets
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Request, Response, UploadFile, File, Form, Header, Query
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, delete, text
from sqlalchemy.exc import IntegrityError
from cryptography.hazmat.primitives.serialization import pkcs12, Encoding, PublicFormat
from cryptography.hazmat.primitives.asymmetric import rsa
from .db import get_db
from .erp_connections import router as erp_connections_router
from .erp_models import ERPCompany, ERPConnection, ERPDocumentScope, ERPKeyScope
from .models import User, Company, Membership, LoginSession, LoginAttempt, ApiKey, Document, Audit, now
from .security import require_user, require_admin, company_access, allowed_companies, audit, digest, passwords, DUMMY_HASH, seal, unseal, cipher
from .schemas import Login, CompanyInput, UserInput, KeyInput, SmtpInput, FiscalSecrets, InvoiceInput

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_URL = os.environ.get('SFE_PUBLIC_URL', 'http://192.100.101.24').rstrip('/')
app = FastAPI(title='SFe-Flow · Recepción y administración', version='3.0.0', docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/static', StaticFiles(directory=ROOT/'static'), name='static')
app.include_router(erp_connections_router)
templates = Jinja2Templates(directory=ROOT/'templates')

@app.middleware('http')
async def headers(request, call_next):
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin = request.headers.get('origin')
        if origin and origin.rstrip('/') != PUBLIC_URL:
            return JSONResponse({'detail':'Origen no permitido.'}, status_code=403)
        length = request.headers.get('content-length')
        if length and (not length.isdigit() or int(length)>4*1024*1024):
            return JSONResponse({'detail':'Solicitud demasiado grande.'}, status_code=413)
    result = await call_next(request)
    result.headers['X-Content-Type-Options']='nosniff'
    result.headers['Referrer-Policy']='same-origin'
    result.headers['X-Frame-Options']='DENY'
    result.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    if not request.url.path.startswith('/static/'):
        result.headers['Cache-Control']='no-store'
    return result

@app.get('/healthz')
def health(db=Depends(get_db)):
    try:
        db.execute(select(User.id).limit(1))
    except Exception:
        return JSONResponse({'status':'error'}, status_code=503)
    return {'status':'ok', 'version':'3.0.0', 'emission_enabled':False}

@app.get('/', response_class=HTMLResponse)
def page(request: Request):
    return templates.TemplateResponse(request=request, name='index.html', context={})

@app.post('/api/v1/auth/login')
def login(payload: Login, request: Request, response: Response, db=Depends(get_db)):
    email=payload.email.strip().lower()
    identity=digest((request.client.host if request.client else 'local')+'|'+email)
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at<now()-900))
    count=db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.identity==identity))
    if count>=10: raise HTTPException(429,'Demasiados intentos. Esperá 15 minutos.')
    user=db.scalar(select(User).where(User.email==email))
    valid=passwords.verify(payload.password, user.password_hash if user else DUMMY_HASH)
    if not valid or not user or not user.active:
        db.add(LoginAttempt(identity=identity)); db.commit()
        raise HTTPException(401,'Correo o contraseña incorrectos.')
    db.execute(delete(LoginSession).where(LoginSession.expires<now()))
    db.execute(delete(LoginAttempt).where(LoginAttempt.identity==identity))
    token=secrets.token_urlsafe(40)
    db.add(LoginSession(token_hash=digest(token), user_id=user.id, csrf=secrets.token_urlsafe(32), expires=now()+8*3600))
    audit(db,user.email,'LOGIN',user.id); db.commit()
    response.set_cookie('sfe_session',token,httponly=True,secure=PUBLIC_URL.startswith('https://'),samesite='lax',max_age=8*3600,path='/')
    return {'status':'ok'}

@app.get('/api/me')
def me(request: Request, user=Depends(require_user)):
    return {'id':user.id,'name':user.name,'email':user.email,'role':user.role,'csrf':request.state.session.csrf,'emission_enabled':False}

@app.post('/api/v1/auth/logout')
def logout(request: Request, response: Response, user=Depends(require_user), db=Depends(get_db)):
    db.execute(delete(LoginSession).where(LoginSession.token_hash==request.state.session.token_hash)); db.commit()
    response.delete_cookie('sfe_session',path='/')
    return {'status':'ok'}

def company_public(c):
    settings=c.settings or {}
    return {'id':c.id,'ruc':c.ruc,'dv':c.dv,'name':c.name,'active':c.active,**settings,
            'has_certificate':bool(c.certificate),'cert_expires':c.cert_expires,
            'smtp_configured':bool(unseal(c.secrets).get('smtp')), 'csc_configured':bool(unseal(c.secrets).get('csc'))}

@app.get('/api/companies')
def companies(user=Depends(require_user), db=Depends(get_db)):
    return [company_public(c) for c in db.scalars(select(Company).where(Company.id.in_(allowed_companies(db,user))).order_by(Company.name))]

def save_company(db, data, company, user):
    body=data.model_dump(mode='json')
    for key in ('ruc','dv','name','active'): setattr(company,key,body.pop(key))
    company.settings=body
    db.add(company)
    try:
        db.flush(); audit(db,user.email,'COMPANY_SAVE',company.id); db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'Ese RUC ya está registrado.')
    return company_public(company)

@app.post('/api/companies',status_code=201)
def create_company(data: CompanyInput,user=Depends(require_admin),db=Depends(get_db)):
    return save_company(db,data,Company(),user)

@app.put('/api/companies/{company_id}')
def update_company(company_id:str,data:CompanyInput,user=Depends(require_admin),db=Depends(get_db)):
    company=company_access(db,user,company_id)
    if data.ruc!=company.ruc: raise HTTPException(409,'El RUC no se puede cambiar; registrá otra empresa.')
    return save_company(db,data,company,user)

@app.post('/api/companies/{company_id}/certificate')
def certificate(company_id:str,password:str=Form(...),certificate:UploadFile=File(...),user=Depends(require_admin),db=Depends(get_db)):
    company=company_access(db,user,company_id)
    content=certificate.file.read(2*1024*1024+1)
    if not content or len(content)>2*1024*1024: raise HTTPException(413,'El certificado debe pesar entre 1 byte y 2 MB.')
    try:
        key,cert,_=pkcs12.load_key_and_certificates(content,password.encode() if password else None)
        if key is None or cert is None or not isinstance(key,rsa.RSAPrivateKey): raise ValueError()
        if key.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)!=cert.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo): raise ValueError()
        if not cert.not_valid_before_utc<=datetime.now(timezone.utc)<cert.not_valid_after_utc: raise ValueError()
    except Exception:
        raise HTTPException(422,'PFX inválido, vencido, no vigente, sin clave RSA o contraseña incorrecta.')
    values=unseal(company.secrets); values['certificate_password']=password
    company.secrets=seal(values); company.certificate=cipher.encrypt(content)
    company.cert_expires=cert.not_valid_after_utc.isoformat()
    audit(db,user.email,'CERTIFICATE_SAVE',company_id); db.commit()
    return {'status':'ok','expires':company.cert_expires,'detail':'Archivo validado y cifrado. No verifica habilitación ante DNIT.'}

@app.put('/api/companies/{company_id}/smtp')
def smtp(company_id:str,data:SmtpInput,user=Depends(require_admin),db=Depends(get_db)):
    company=company_access(db,user,company_id)
    values=unseal(company.secrets); previous=values.get('smtp',{})
    settings=data.model_dump()
    if not settings['password']: settings['password']=previous.get('password','')
    if not settings['password']: raise HTTPException(422,'Ingresá la contraseña SMTP.')
    values['smtp']=settings; company.secrets=seal(values)
    audit(db,user.email,'SMTP_SAVE',company_id); db.commit()
    return {'status':'saved','detail':'Configuración guardada. No se envió ningún correo ni se verificó conexión SMTP.'}

@app.put('/api/companies/{company_id}/csc')
def csc(company_id:str,data:FiscalSecrets,user=Depends(require_admin),db=Depends(get_db)):
    company=company_access(db,user,company_id); values=unseal(company.secrets)
    values['csc']=data.model_dump(); company.secrets=seal(values)
    audit(db,user.email,'CSC_SAVE',company_id); db.commit()
    return {'status':'saved'}

@app.get('/api/users')
def users(user=Depends(require_admin),db=Depends(get_db)):
    return [{'id':u.id,'name':u.name,'email':u.email,'role':u.role,'active':u.active,
             'company_ids':[] if u.role=='admin' else list(db.scalars(select(Membership.company_id).where(Membership.user_id==u.id)))}
            for u in db.scalars(select(User).order_by(User.name))]

def save_user(db,data,u,actor):
    if u.id==actor.id and (not data.active or data.role!='admin'):
        raise HTTPException(409,'No podés desactivar o quitar el rol administrador de tu propia cuenta.')
    companies=set() if data.role=='admin' else set(data.company_ids)
    existing=set(db.scalars(select(Company.id).where(Company.id.in_(companies)))) if companies else set()
    if companies!=existing: raise HTTPException(422,'Hay empresas inexistentes.')
    if not u.id and not data.password: raise HTTPException(422,'La contraseña es obligatoria.')
    u.name=data.name.strip(); u.email=data.email.strip().lower(); u.role=data.role; u.active=data.active
    if data.password: u.password_hash=passwords.hash(data.password)
    db.add(u)
    try:
        db.flush()
        db.execute(delete(Membership).where(Membership.user_id==u.id))
        for company_id in companies: db.add(Membership(user_id=u.id,company_id=company_id))
        db.execute(delete(LoginSession).where(LoginSession.user_id==u.id))
        audit(db,actor.email,'USER_SAVE',u.id); db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'El correo ya está registrado.')
    return {'id':u.id,'status':'saved'}

@app.post('/api/users',status_code=201)
def user_create(data:UserInput,user=Depends(require_admin),db=Depends(get_db)):
    return save_user(db,data,User(),user)

@app.put('/api/users/{user_id}')
def user_update(user_id:str,data:UserInput,user=Depends(require_admin),db=Depends(get_db)):
    target=db.get(User,user_id)
    if not target: raise HTTPException(404,'Usuario no encontrado.')
    return save_user(db,data,target,user)

@app.get('/api/keys')
def keys(user=Depends(require_admin),db=Depends(get_db)):
    rows = db.execute(
        select(ApiKey, ERPConnection).outerjoin(ERPKeyScope, ERPKeyScope.key_id == ApiKey.id)
        .outerjoin(ERPCompany, ERPCompany.id == ERPKeyScope.link_id)
        .outerjoin(ERPConnection, ERPConnection.id == ERPCompany.connection_id)
        .order_by(ApiKey.created_at.desc())
    )
    return [{'id': key.id, 'company_id': key.company_id, 'name': key.name, 'prefix': key.prefix,
             'active': key.active, 'created_at': key.created_at,
             'connection_name': connection.name if connection else None,
             'connection_paused': not connection.active if connection else False}
            for key, connection in rows]


@app.post('/api/keys',status_code=201)
def key_create(data:KeyInput,user=Depends(require_admin),db=Depends(get_db)):
    company=company_access(db,user,data.company_id)
    if not company.active: raise HTTPException(409,'La empresa está inactiva.')
    token='sfe_'+secrets.token_urlsafe(36)
    key=ApiKey(company_id=company.id,name=data.name,token_hash=digest(token),prefix=token[:12])
    db.add(key); db.flush(); audit(db,user.email,'KEY_CREATE',key.id); db.commit()
    return {'id':key.id,'token':token,'detail':'Copiá esta clave ahora. No volverá a mostrarse.'}

@app.delete('/api/keys/{key_id}')
def key_revoke(key_id:str,user=Depends(require_admin),db=Depends(get_db)):
    key=db.get(ApiKey,key_id)
    if not key: raise HTTPException(404,'Clave no encontrada.')
    key.active=False; audit(db,user.email,'KEY_REVOKE',key.id); db.commit()
    return {'status':'revoked'}

def erp_company(request:Request, authorization:str=Header(default=''),db=Depends(get_db)):
    if not authorization.startswith('Bearer '): raise HTTPException(401,'Se requiere Bearer API key.')
    key=db.scalar(select(ApiKey).where(ApiKey.token_hash==digest(authorization[7:]),ApiKey.active.is_(True)))
    company=db.get(Company,key.company_id) if key else None
    if not company or not company.active: raise HTTPException(401,'Credencial inválida o empresa inactiva.')
    scope = db.get(ERPKeyScope, key.id)
    if scope:
        link = db.get(ERPCompany, scope.link_id)
        connection = db.get(ERPConnection, link.connection_id) if link else None
        if not connection or not connection.active or link.company_id != company.id:
            raise HTTPException(401, 'Conexión ERP desactivada.')
        request.state.erp_connection_id = connection.id
    return company

def doc_public(d):
    return {'id':d.id,'company_id':d.company_id,'number':d.number,'client_name':d.client_name,'issue_date':d.issue_date,
            'amount':str(d.amount),'currency':'PYG','status':d.status,'created_at':d.created_at,'fiscal_ref':d.fiscal_ref,
            'sent_to_sifen':False,'cdc':None}

@app.post('/api/v1/erp/facturas/emitir',status_code=202)
def receive_invoice(data:InvoiceInput,request:Request,ruc_emisor:str=Query(...),ambiente:str='HOMOLOGACION',
                    idempotency_key:str=Header(alias='Idempotency-Key',min_length=8,max_length=128),
                    company=Depends(erp_company),db=Depends(get_db)):
    if ruc_emisor.strip()!=company.ruc: raise HTTPException(403,'La clave no corresponde al RUC emisor.')
    origin_connection = getattr(request.state, 'erp_connection_id', None)
    if origin_connection:
        idempotency_key = 'erp:' + digest(origin_connection + ':' + idempotency_key)
    if ambiente!='HOMOLOGACION': raise HTTPException(409,'Producción no habilitada. Esta versión solo recibe documentos para preparación.')
    if not company.settings.get('timbrado'): raise HTTPException(422,'Configurá el timbrado de la empresa antes de recibir documentos.')
    body=data.model_dump(mode='json')
    request_hash=digest(json.dumps({'body':body,'ambiente':ambiente},sort_keys=True,separators=(',',':')))
    existing=db.scalar(select(Document).where(Document.company_id==company.id,Document.idempotency_key==idempotency_key))
    if existing:
        if existing.request_hash!=request_hash: raise HTTPException(409,'La clave de idempotencia ya fue usada con otro contenido.')
        return {**doc_public(existing),'replayed':True,'detail':'Recepción local. No constituye emisión ni aprobación fiscal.'}
    amount=sum((i.cantidad*i.precio_unitario for i in data.items),Decimal('0')).quantize(Decimal('0.000001'))
    if amount>=Decimal('100000000000000000'): raise HTTPException(422,'Importe fuera del rango permitido.')
    ref=f"{ambiente}/{company.settings['timbrado']}/{company.settings['establecimiento']}/{company.settings['punto_expedicion']}/{data.numero_documento:07d}"
    doc=Document(company_id=company.id,idempotency_key=idempotency_key,request_hash=request_hash,fiscal_ref=ref,
                 number=data.numero_documento,client_name=data.cliente_razon_social,issue_date=str(data.fecha_emision),
                 amount=amount,payload=body,company_snapshot={'ruc':company.ruc,'dv':company.dv,'name':company.name,**company.settings})
    db.add(doc)
    try:
        db.flush()
        if origin_connection:
            db.add(ERPDocumentScope(document_id=doc.id, connection_id=origin_connection))
        audit(db,'ERP:'+company.ruc,'DOCUMENT_RECEIVED',doc.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing=db.scalar(select(Document).where(Document.company_id==company.id,Document.idempotency_key==idempotency_key))
        if existing and existing.request_hash==request_hash:
            return {**doc_public(existing),'replayed':True,'detail':'Recepción local. No constituye emisión ni aprobación fiscal.'}
        raise HTTPException(409,'Ya existe un documento con esa numeración o clave de idempotencia.')
    return {**doc_public(doc),'replayed':False,'detail':'Recibido y almacenado. Pendiente de validación; no enviado a SIFEN.'}

@app.get('/api/v1/erp/documentos/{document_id}')
def erp_status(document_id:str,request:Request,company=Depends(erp_company),db=Depends(get_db)):
    doc=db.get(Document,document_id)
    if not doc or doc.company_id!=company.id: raise HTTPException(404,'Documento no encontrado.')
    origin_connection = getattr(request.state, 'erp_connection_id', None)
    if origin_connection:
        owner = db.get(ERPDocumentScope, doc.id)
        if not owner or owner.connection_id != origin_connection:
            raise HTTPException(404,'Documento no encontrado.')
    return doc_public(doc)

@app.get('/api/documents')
def documents(company_id:str|None=None,limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),user=Depends(require_user),db=Depends(get_db)):
    query=select(Document).where(Document.company_id.in_(allowed_companies(db,user)))
    if company_id: query=query.where(Document.company_id==company_id)
    return [doc_public(d) for d in db.scalars(query.order_by(Document.created_at.desc(),Document.id).offset(offset).limit(limit))]

@app.get('/api/documents/{document_id}')
def document_detail(document_id:str,user=Depends(require_user),db=Depends(get_db)):
    doc=db.get(Document,document_id)
    if not doc: raise HTTPException(404,'Documento no encontrado.')
    company_access(db,user,doc.company_id)
    return {**doc_public(doc),'payload':doc.payload,'issuer':doc.company_snapshot}

@app.get('/api/dashboard')
def dashboard(user=Depends(require_user),db=Depends(get_db)):
    scope=allowed_companies(db,user)
    companies=db.scalar(select(func.count()).select_from(Company).where(Company.id.in_(scope)))
    docs=db.scalar(select(func.count()).select_from(Document).where(Document.company_id.in_(scope)))
    groups=db.execute(select(Document.issue_date,func.count()).where(Document.company_id.in_(scope)).group_by(Document.issue_date).order_by(Document.issue_date.desc()).limit(14)).all()
    return {'companies':companies,'documents':docs,'pending':docs,'approved':0,'emission_enabled':False,
            'series':[{'date':d,'count':n} for d,n in reversed(groups)]}

@app.get('/api/audit')
def events(user=Depends(require_admin),db=Depends(get_db)):
    return [{'actor':a.actor,'action':a.action,'target':a.target,'created_at':a.created_at}
            for a in db.scalars(select(Audit).order_by(Audit.created_at.desc(),Audit.id).limit(100))]
