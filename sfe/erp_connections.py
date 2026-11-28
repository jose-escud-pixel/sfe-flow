"""Catálogo de conexiones ERP y vínculos de emisores."""
from http.client import HTTPSConnection, HTTPException as InvalidHTTP
from pathlib import Path
import ipaddress
import json
import re
import secrets
import socket
import ssl

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .db import get_db
from .erp_models import ERPCompany, ERPConnection, ERPKeyScope
from .models import ApiKey, Company
from .security import audit, digest, require_admin, seal, unseal

router = APIRouter(prefix='/api/erp-connections', dependencies=[Depends(require_admin)])
TARGET_FILE = Path('/etc/sfe-flow/erp-targets.json')
CONTEXT = ssl.create_default_context()
MAX_BYTES = 512 * 1024
DEFAULT = {'label': 'AranduJAR · .11', 'host': 'arandujar.net',
           'address': '192.100.101.11', 'port': 443, 'public_port': 5001}


class ConnectionInput(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    target: str = Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,62}$')
    token: SecretStr = Field(min_length=16, max_length=256)


class ConnectionEdit(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    target: str | None = None
    token: SecretStr | None = Field(default=None, min_length=16, max_length=256)


class KeyLabel(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)


class CatalogCompany(BaseModel):
    external_id: str = Field(pattern=r'^[A-Za-z0-9_.:-]{1,100}$')
    ruc: str = Field(pattern=r'^[0-9]{5,8}$')
    dv: str = Field(pattern=r'^[0-9]$')
    name: str = Field(min_length=2, max_length=200)
    address: str = Field(default='', max_length=250)
    email: str = Field(default='', max_length=254)
    phone: str = Field(default='', max_length=40)


class Catalog(BaseModel):
    companies: list[CatalogCompany] = Field(max_length=200)


class LinkInput(BaseModel):
    company_ids: list[str] = Field(min_length=1, max_length=200)


def targets():
    result = {'arandujar': DEFAULT}
    if TARGET_FILE.is_file():
        configured = json.loads(TARGET_FILE.read_text())
        if not isinstance(configured, dict) or 'arandujar' in configured:
            raise RuntimeError('Invalid ERP target configuration.')
        for name, endpoint in configured.items():
            if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,62}', name):
                raise RuntimeError('Invalid ERP target name.')
            if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', endpoint['host']):
                raise RuntimeError('Invalid ERP host.')
            ipaddress.ip_address(endpoint['address'])
            if not all(type(endpoint[k]) is int and 1 <= endpoint[k] <= 65535
                       for k in ('port', 'public_port')):
                raise RuntimeError('Invalid ERP port.')
            result[name] = endpoint
    return result


class EndpointConnection(HTTPSConnection):
    def __init__(self, target):
        super().__init__(target['host'], port=target['public_port'], timeout=6, context=CONTEXT)
        self.destination = (target['address'], target['port'])

    def connect(self):
        raw = socket.create_connection(self.destination, timeout=self.timeout)
        try:
            self.sock = CONTEXT.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def catalog(target_name, token):
    destination = targets().get(target_name)
    if destination is None:
        raise HTTPException(409, 'El servidor de esta conexión ERP no está configurado.')
    connection = EndpointConnection(destination)
    try:
        connection.request(
            'GET', '/api/integraciones/sfe/empresas-propias',
            headers={'Host': f"{destination['host']}:{destination['public_port']}",
                     'Authorization': 'Bearer ' + token, 'Accept': 'application/json'},
        )
        response = connection.getresponse()
        if response.status != 200 or response.getheader('Content-Type', '').split(';')[0] != 'application/json':
            raise HTTPException(502, f'El ERP devolvió HTTP {response.status}. Revisá su API y su clave de lectura.')
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise HTTPException(502, 'El catálogo excede el tamaño permitido.')
        result = Catalog.model_validate_json(body).companies
        if len({row.external_id for row in result}) != len(result):
            raise HTTPException(502, 'El ERP devolvió identificadores de empresa duplicados.')
        return result
    except (OSError, InvalidHTTP, ValueError):
        raise HTTPException(502, 'No se pudo consultar el catálogo del ERP por HTTPS.') from None
    finally:
        connection.close()


def connection_row(db, connection_id, require_active=True, lock=False):
    row = db.get(ERPConnection, connection_id, with_for_update=lock)
    if row is None or (require_active and not row.active):
        raise HTTPException(404, 'Conexión ERP no encontrada o desactivada.')
    return row


def public(connection):
    return {'id': connection.id, 'name': connection.name,
            'target': connection.target, 'active': connection.active}


def commit(db, detail):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail) from None


@router.get('/targets')
def list_targets():
    return [{'id': key, 'label': value['label']} for key, value in targets().items()]


@router.get('')
def list_connections(db=Depends(get_db)):
    return [public(row) for row in db.scalars(select(ERPConnection).order_by(ERPConnection.name))]


@router.post('', status_code=201)
def create(data: ConnectionInput, user=Depends(require_admin), db=Depends(get_db)):
    token = data.token.get_secret_value()
    name = data.name.strip()
    if len(name) < 2 or not re.fullmatch(r'[A-Za-z0-9_.~-]{16,256}', token):
        raise HTTPException(422, 'Revisá el nombre y el formato de la clave de lectura.')
    catalog(data.target, token)
    row = ERPConnection(name=name, target=data.target, credentials=seal({'token': token}))
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Ya existe una conexión con ese nombre.') from None
    audit(db, user.email, 'ERP_CONNECTION_CREATE', row.id)
    commit(db, 'Ya existe una conexión con ese nombre.')
    return public(row)


@router.put('/{connection_id}')
def update(connection_id: str, data: ConnectionEdit, user=Depends(require_admin), db=Depends(get_db)):
    row = connection_row(db, connection_id, require_active=False, lock=True)
    name = data.name.strip()
    if data.target is not None and data.target != row.target:
        raise HTTPException(409, 'Registrá una conexión nueva para otro servidor ERP.')
    token = data.token.get_secret_value() if data.token else None
    if len(name) < 2 or (token and not re.fullmatch(r'[A-Za-z0-9_.~-]{16,256}', token)):
        raise HTTPException(422, 'Revisá el nombre y la clave técnica.')
    if token:
        catalog(row.target, token)
        row.credentials = seal({'token': token})
    row.name = name
    audit(db, user.email, 'ERP_CONNECTION_UPDATE', row.id)
    commit(db, 'Ya existe una conexión con ese nombre.')
    return public(row)


@router.post('/{connection_id}/test')
def test_connection(connection_id: str, db=Depends(get_db)):
    row = connection_row(db, connection_id, require_active=False)
    entries = catalog(row.target, unseal(row.credentials)['token'])
    return {'status': 'ok', 'company_count': len(entries)}


@router.post('/{connection_id}/disable')
def disable(connection_id: str, user=Depends(require_admin), db=Depends(get_db)):
    row = connection_row(db, connection_id, require_active=False, lock=True)
    if row.active:
        row.active = False
        audit(db, user.email, 'ERP_CONNECTION_DISABLE', row.id)
        db.commit()
    return public(row)


@router.post('/{connection_id}/enable')
def enable(connection_id: str, user=Depends(require_admin), db=Depends(get_db)):
    row = connection_row(db, connection_id, require_active=False, lock=True)
    if not row.active:
        catalog(row.target, unseal(row.credentials)['token'])
        row.active = True
        audit(db, user.email, 'ERP_CONNECTION_ENABLE', row.id)
        db.commit()
    return public(row)


@router.get('/{connection_id}/catalog')
def connection_catalog(connection_id: str, db=Depends(get_db)):
    row = connection_row(db, connection_id)
    external = set(db.scalars(select(ERPCompany.external_id).where(ERPCompany.connection_id == row.id)))
    entries = catalog(row.target, unseal(row.credentials)['token'])
    return {'companies': [{**entry.model_dump(), 'linked': entry.external_id in external} for entry in entries]}


@router.get('/{connection_id}/companies')
def links(connection_id: str, db=Depends(get_db)):
    row = connection_row(db, connection_id, require_active=False)
    records = db.execute(select(ERPCompany, Company).join(Company, Company.id == ERPCompany.company_id)
                         .where(ERPCompany.connection_id == row.id).order_by(Company.name))
    active_keys = set(db.scalars(
        select(ERPKeyScope.link_id).join(ApiKey, ApiKey.id == ERPKeyScope.key_id)
        .join(ERPCompany, ERPCompany.id == ERPKeyScope.link_id)
        .where(ERPCompany.connection_id == row.id, ApiKey.active.is_(True))
    ))
    return [{'id': link.id, 'company_id': company.id, 'name': company.name, 'ruc': company.ruc,
             'dv': company.dv, 'active': company.active, 'has_key': link.id in active_keys}
            for link, company in records]


@router.post('/{connection_id}/companies', status_code=201)
def link_companies(connection_id: str, data: LinkInput, user=Depends(require_admin), db=Depends(get_db)):
    row = connection_row(db, connection_id, lock=True)
    selected = set(data.company_ids)
    available = {entry.external_id: entry for entry in catalog(row.target, unseal(row.credentials)['token'])}
    if not selected <= available.keys():
        raise HTTPException(422, 'Una empresa seleccionada ya no está disponible en el ERP.')
    applied = []
    try:
        for key in sorted(selected):
            details = available[key]
            original = db.scalar(select(ERPCompany).where(ERPCompany.connection_id == row.id,
                                                          ERPCompany.external_id == key))
            if original:
                company = db.get(Company, original.company_id)
                if (company.ruc, company.dv) != (details.ruc, details.dv):
                    raise HTTPException(409, 'El ERP cambió el RUC de una empresa ya vinculada.')
                applied.append(original.id)
                continue
            company = db.scalar(select(Company).where(Company.ruc == details.ruc))
            if company and company.dv != details.dv:
                raise HTTPException(409, 'El dígito verificador difiere de la ficha fiscal existente.')
            if company is None:
                company = Company(ruc=details.ruc, dv=details.dv, name=details.name, active=True,
                                  settings={'address': details.address, 'email': details.email, 'phone': details.phone,
                                            'establecimiento': '001', 'punto_expedicion': '001'})
                db.add(company)
                db.flush()
            link = ERPCompany(connection_id=row.id, company_id=company.id, external_id=key)
            db.add(link)
            db.flush()
            audit(db, user.email, 'ERP_COMPANY_LINK', link.id)
            applied.append(link.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'La empresa ya fue vinculada o existe otro registro con el mismo RUC.') from None
    except HTTPException:
        db.rollback()
        raise
    return {'linked': applied}


@router.post('/{connection_id}/companies/{link_id}/keys', status_code=201)
def issue_key(connection_id: str, link_id: str, data: KeyLabel,
              user=Depends(require_admin), db=Depends(get_db)):
    row = connection_row(db, connection_id, lock=True)
    link = db.get(ERPCompany, link_id)
    if link is None or link.connection_id != row.id:
        raise HTTPException(404, 'Vínculo no encontrado en esa conexión.')
    company = db.get(Company, link.company_id)
    if not company.active:
        raise HTTPException(409, 'La empresa está inactiva.')
    existing = db.scalar(select(ApiKey.id).join(ERPKeyScope, ERPKeyScope.key_id == ApiKey.id)
                         .where(ERPKeyScope.link_id == link.id, ApiKey.active.is_(True)).limit(1))
    if existing:
        raise HTTPException(409, 'Este vínculo ya tiene una clave de envío activa.')
    name = data.name.strip() if data.name else f'{row.name} · {company.name}'[:100]
    if len(name) < 2:
        raise HTTPException(422, 'Ingresá un nombre para la clave.')
    token = 'sfe_' + secrets.token_urlsafe(36)
    key = ApiKey(company_id=company.id, name=name, token_hash=digest(token), prefix=token[:12])
    db.add(key)
    db.flush()
    db.add(ERPKeyScope(key_id=key.id, link_id=link.id))
    audit(db, user.email, 'ERP_CONNECTION_KEY_CREATE', key.id)
    db.commit()
    return {'id': key.id, 'token': token}
