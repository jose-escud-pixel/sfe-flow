"""Initial PostgreSQL schema. Frozen DDL for release 3.0.0."""
from alembic import op
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.execute('CREATE TABLE audit_events (\n\tid VARCHAR(36) NOT NULL, \n\tactor VARCHAR(254) NOT NULL, \n\taction VARCHAR(80) NOT NULL, \n\ttarget VARCHAR(100) NOT NULL, \n\tcreated_at INTEGER NOT NULL, \n\tPRIMARY KEY (id)\n)')
    op.execute('CREATE INDEX ix_audit_events_created_at ON audit_events (created_at)')
    op.execute('CREATE TABLE companies (\n\tid VARCHAR(36) NOT NULL, \n\truc VARCHAR(8) NOT NULL, \n\tdv VARCHAR(1) NOT NULL, \n\tname VARCHAR(200) NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tsettings JSON NOT NULL, \n\tsecrets BYTEA, \n\tcertificate BYTEA, \n\tcert_expires VARCHAR(40), \n\tcreated_at INTEGER NOT NULL, \n\tPRIMARY KEY (id), \n\tUNIQUE (ruc)\n)')
    op.execute('CREATE TABLE login_attempts (\n\tid VARCHAR(36) NOT NULL, \n\tidentity VARCHAR(64) NOT NULL, \n\tcreated_at INTEGER NOT NULL, \n\tPRIMARY KEY (id)\n)')
    op.execute('CREATE INDEX ix_login_attempts_created_at ON login_attempts (created_at)')
    op.execute('CREATE INDEX ix_login_attempts_identity ON login_attempts (identity)')
    op.execute('CREATE TABLE users (\n\tid VARCHAR(36) NOT NULL, \n\temail VARCHAR(254) NOT NULL, \n\tname VARCHAR(120) NOT NULL, \n\tpassword_hash TEXT NOT NULL, \n\trole VARCHAR(20) NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tcreated_at INTEGER NOT NULL, \n\tPRIMARY KEY (id), \n\tUNIQUE (email)\n)')
    op.execute('CREATE TABLE api_keys (\n\tid VARCHAR(36) NOT NULL, \n\tcompany_id VARCHAR(36) NOT NULL, \n\tname VARCHAR(100) NOT NULL, \n\ttoken_hash VARCHAR(64) NOT NULL, \n\tprefix VARCHAR(16) NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tcreated_at INTEGER NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(company_id) REFERENCES companies (id), \n\tUNIQUE (token_hash)\n)')
    op.execute('CREATE INDEX ix_api_keys_company_id ON api_keys (company_id)')
    op.execute('CREATE TABLE documents (\n\tid VARCHAR(36) NOT NULL, \n\tcompany_id VARCHAR(36) NOT NULL, \n\tidempotency_key VARCHAR(128) NOT NULL, \n\trequest_hash VARCHAR(64) NOT NULL, \n\tfiscal_ref VARCHAR(100) NOT NULL, \n\tnumber INTEGER NOT NULL, \n\tclient_name VARCHAR(200) NOT NULL, \n\tissue_date VARCHAR(10) NOT NULL, \n\tamount NUMERIC(24, 6) NOT NULL, \n\tpayload JSON NOT NULL, \n\tcompany_snapshot JSON NOT NULL, \n\tstatus VARCHAR(40) NOT NULL, \n\tcreated_at INTEGER NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_document_request UNIQUE (company_id, idempotency_key), \n\tCONSTRAINT uq_document_fiscal_ref UNIQUE (company_id, fiscal_ref), \n\tFOREIGN KEY(company_id) REFERENCES companies (id)\n)')
    op.execute('CREATE INDEX ix_documents_company_id ON documents (company_id)')
    op.execute('CREATE INDEX ix_documents_created_at ON documents (created_at)')
    op.execute('CREATE INDEX ix_documents_status ON documents (status)')
    op.execute('CREATE TABLE login_sessions (\n\ttoken_hash VARCHAR(64) NOT NULL, \n\tuser_id VARCHAR(36) NOT NULL, \n\tcsrf VARCHAR(64) NOT NULL, \n\texpires INTEGER NOT NULL, \n\tPRIMARY KEY (token_hash), \n\tFOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE\n)')
    op.execute('CREATE INDEX ix_login_sessions_expires ON login_sessions (expires)')
    op.execute('CREATE INDEX ix_login_sessions_user_id ON login_sessions (user_id)')
    op.execute('CREATE TABLE memberships (\n\tuser_id VARCHAR(36) NOT NULL, \n\tcompany_id VARCHAR(36) NOT NULL, \n\tPRIMARY KEY (user_id, company_id), \n\tFOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, \n\tFOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE\n)')

def downgrade():
    raise RuntimeError("Restaurar respaldo revisado; no borrar tablas automáticamente.")
