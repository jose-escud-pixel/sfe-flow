import os
if os.environ.get('SFE_TESTING') != '1' or not os.environ.get('SFE_ISOLATED_TESTS') or os.environ.get('SFE_ISOLATED_TESTS') != os.environ.get('DATABASE_URL'):
    raise RuntimeError('Ejecutá scripts/comprobar.py: las pruebas requieren una base aislada.')
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from fastapi.testclient import TestClient
from sqlalchemy import select, delete
from sfe.db import Session, engine, Base
from sfe.models import User, Company, Document, LoginSession, ApiKey
from sfe.security import passwords
from sfe.app import app

class AppTests(unittest.TestCase):
    def setUp(self):
        with Session.begin() as db:
            for table in reversed(Base.metadata.sorted_tables): db.execute(delete(table))
            db.add(User(email='admin@example.test',name='Administrador de prueba',password_hash=passwords.hash('TestPass123456!'),role='admin',active=True))
        self.client=TestClient(app)
        self.login(self.client,'admin@example.test','TestPass123456!')
    def tearDown(self): self.client.close()
    def login(self,client,email,password):
        response=client.post('/api/v1/auth/login',json={'email':email,'password':password})
        self.assertEqual(response.status_code,200,response.text)
        response=client.get('/api/me'); self.assertEqual(response.status_code,200,response.text)
        client.headers['X-CSRF-Token']=response.json()['csrf']
    def company(self,ruc='80012345'):
        r=self.client.post('/api/companies',json={'ruc':ruc,'dv':'1','name':'Empresa de prueba '+ruc,'timbrado':'12345678'})
        self.assertEqual(r.status_code,201,r.text); return r.json()
    def key(self,company):
        r=self.client.post('/api/keys',json={'company_id':company['id'],'name':'Arandu pruebas'})
        self.assertEqual(r.status_code,201,r.text); return r.json()
    def payload(self):
        return {'numero_documento':1,'cliente_ruc':'1234567','cliente_dv':'1','cliente_razon_social':'Cliente de prueba',
                'fecha_emision':'2026-11-08','items':[{'codigo':'P1','descripcion':'Producto','cantidad':'2','precio_unitario':'12500.50','tasa_iva':10}]}
    def receive(self,c,key,payload=None,idem='pedido-001'):
        return self.client.post('/api/v1/erp/facturas/emitir',params={'ruc_emisor':c['ruc']},
             headers={'Authorization':'Bearer '+key['token'],'Idempotency-Key':idem},json=payload or self.payload())
    def test_login_required_and_no_admin_bypass(self):
        anon=TestClient(app)
        for path in ['/api/me','/api/companies','/api/documents','/api/users','/api/keys','/api/audit']:
            self.assertEqual(anon.get(path).status_code,401)
        self.assertEqual(anon.post('/api/v1/auth/login',json={'email':'Admin','password':'Admin'}).status_code,401)
        cookie=self.client.cookies.get('sfe_session')
        self.assertTrue(cookie)
        self.assertEqual(self.client.get('/healthz').json()['emission_enabled'],False)
        anon.close()
    def test_csrf_and_origin(self):
        self.client.headers.pop('X-CSRF-Token')
        self.assertEqual(self.client.post('/api/companies',json={'ruc':'80012345','dv':'1','name':'Empresa'}).status_code,403)
        self.assertEqual(self.client.post('/api/v1/auth/login',headers={'Origin':'https://evil.test'},json={'email':'admin@example.test','password':'TestPass123456!'}).status_code,403)
    def test_company_persistence_and_unique_ruc(self):
        c=self.company()
        engine.dispose()
        self.assertEqual(self.client.get('/api/companies').json()[0]['name'],c['name'])
        self.assertEqual(self.client.post('/api/companies',json={'ruc':c['ruc'],'dv':'1','name':'Duplicada'}).status_code,409)
    def test_document_idempotency_and_numeric_total(self):
        c=self.company(); key=self.key(c)
        first=self.receive(c,key); self.assertEqual(first.status_code,202,first.text)
        self.assertEqual(first.json()['amount'],'25001.000000')
        self.assertEqual(first.json()['status'],'PENDIENTE_VALIDACION')
        self.assertFalse(first.json()['sent_to_sifen']); self.assertIsNone(first.json()['cdc'])
        second=self.receive(c,key); self.assertEqual(second.json()['id'],first.json()['id'])
        self.assertTrue(second.json()['replayed'])
        changed=self.payload(); changed['cliente_razon_social']='Otro nombre'
        self.assertEqual(self.receive(c,key,changed).status_code,409)
        self.assertEqual(self.receive(c,key,idem='otro-pedido').status_code,409)
        engine.dispose()
        self.assertEqual(self.client.get('/api/dashboard').json()['documents'],1)
        self.assertEqual(self.client.get('/api/v1/erp/documentos/'+first.json()['id'],headers={'Authorization':'Bearer '+key['token']}).status_code,200)
    def test_no_production_and_invalid_invoice(self):
        c=self.company(); key=self.key(c)
        self.assertEqual(self.client.post('/api/v1/erp/facturas/emitir',params={'ruc_emisor':c['ruc'],'ambiente':'PRODUCCION'},headers={'Authorization':'Bearer '+key['token'],'Idempotency-Key':'pedido-123'},json=self.payload()).status_code,409)
        for patch in [{'items':[]},{'numero_documento':0},{'numero_documento':True},{'fecha_emision':'no-fecha'}]:
            self.assertEqual(self.receive(c,key,{**self.payload(),**patch}).status_code,422)
        data=self.payload(); data['items'][0]['tasa_iva']=7
        self.assertEqual(self.receive(c,key,data).status_code,422)
    def test_tenant_isolation_and_revocation(self):
        a=self.company(); b=self.company('80099999'); ka=self.key(a); kb=self.key(b)
        doc=self.receive(a,ka).json()
        self.assertEqual(self.receive(a,kb).status_code,403)
        self.assertEqual(self.client.get('/api/v1/erp/documentos/'+doc['id'],headers={'Authorization':'Bearer '+kb['token']}).status_code,404)
        response=self.client.post('/api/users',json={'email':'viewer@example.test','name':'Lector','password':'ViewerPass1234!','company_ids':[b['id']],'role':'viewer'})
        self.assertEqual(response.status_code,201,response.text)
        viewer=TestClient(app); self.login(viewer,'viewer@example.test','ViewerPass1234!')
        self.assertEqual([c['id'] for c in viewer.get('/api/companies').json()],[b['id']])
        self.assertEqual(viewer.get('/api/documents').json(),[])
        self.assertEqual(viewer.get('/api/documents/'+doc['id']).status_code,404)
        self.assertEqual(viewer.get('/api/users').status_code,403)
        self.client.delete('/api/keys/'+ka['id'])
        self.assertEqual(self.receive(a,ka).status_code,401)
        viewer.close()
    def test_encrypted_configuration_and_invalid_certificate(self):
        c=self.company()
        response=self.client.put('/api/companies/'+c['id']+'/csc',json={'id_csc':'0001','csc':'secret-csc-test'})
        self.assertEqual(response.status_code,200,response.text)
        response=self.client.put('/api/companies/'+c['id']+'/smtp',json={'host':'smtp.example.test','port':587,'username':'operator','password':'smtp-secret-test','sender':'op@example.test'})
        self.assertEqual(response.status_code,200,response.text)
        with Session() as db:
            stored=db.get(Company,c['id']).secrets
            self.assertNotIn(b'secret-csc-test',stored); self.assertNotIn(b'smtp-secret-test',stored)
        public=self.client.get('/api/companies').text
        self.assertNotIn('smtp-secret-test',public)
        self.assertEqual(self.client.post('/api/companies/'+c['id']+'/certificate',files={'certificate':('bad.pfx',b'garbage')},data={'password':'123456'}).status_code,422)
    def test_real_pfx_encrypted(self):
        c=self.company(); key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'TEST ONLY')])
        cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(datetime.now(timezone.utc)-timedelta(days=1)).not_valid_after(datetime.now(timezone.utc)+timedelta(days=1)).sign(key,hashes.SHA256())
        content=pkcs12.serialize_key_and_certificates(b'test',key,cert,None,serialization.BestAvailableEncryption(b'test-password'))
        response=self.client.post('/api/companies/'+c['id']+'/certificate',files={'certificate':('test.pfx',content)},data={'password':'test-password'})
        self.assertEqual(response.status_code,200,response.text)
        with Session() as db: self.assertNotEqual(db.get(Company,c['id']).certificate,content)
    def test_passwords_and_logout(self):
        with Session() as db:
            user=db.scalar(select(User)); self.assertTrue(user.password_hash.startswith('$argon2'))
        self.assertEqual(self.client.post('/api/v1/auth/logout').status_code,200)
        self.assertEqual(self.client.get('/api/me').status_code,401)
    def test_no_self_admin_lockout(self):
        user=self.client.get('/api/me').json()
        r=self.client.put('/api/users/'+user['id'],json={'email':user['email'],'name':user['name'],'active':False,'role':'admin'})
        self.assertEqual(r.status_code,409)
    def test_assets_and_csp(self):
        for url in ['/','/static/app.css','/static/app.js']:
            r=self.client.get(url); self.assertEqual(r.status_code,200,r.text[:100])
        self.assertIn("frame-ancestors 'none'",r.headers['content-security-policy'])
    @unittest.skipUnless(engine.dialect.name=='postgresql','Concurrencia requiere PostgreSQL real')
    def test_concurrent_duplicate_requests(self):
        c=self.company(); k=self.key(c)
        def send(_):
            with TestClient(app) as client:
                return client.post('/api/v1/erp/facturas/emitir',params={'ruc_emisor':c['ruc']},headers={'Authorization':'Bearer '+k['token'],'Idempotency-Key':'same-request'},json=self.payload())
        with ThreadPoolExecutor(max_workers=4) as pool: responses=list(pool.map(send,range(4)))
        self.assertEqual([r.status_code for r in responses],[202]*4)
        self.assertEqual(len({r.json()['id'] for r in responses}),1)
