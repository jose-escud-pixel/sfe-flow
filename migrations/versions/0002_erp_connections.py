"""Add ERP connections and optional scoping for existing API keys."""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'erp_connections',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('name', sa.String(100), nullable=False, unique=True),
        sa.Column('target', sa.String(63), nullable=False),
        sa.Column('credentials', sa.LargeBinary, nullable=False),
        sa.Column('active', sa.Boolean, nullable=False),
    )
    op.create_table(
        'erp_company_links',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('connection_id', sa.String(36), sa.ForeignKey('erp_connections.id'), nullable=False),
        sa.Column('company_id', sa.String(36), sa.ForeignKey('companies.id'), nullable=False),
        sa.Column('external_id', sa.String(100), nullable=False),
        sa.UniqueConstraint('connection_id', 'company_id', name='uq_erp_link_company'),
        sa.UniqueConstraint('connection_id', 'external_id', name='uq_erp_link_external'),
    )
    op.create_table(
        'erp_key_scopes',
        sa.Column('key_id', sa.String(36), sa.ForeignKey('api_keys.id'), primary_key=True),
        sa.Column('link_id', sa.String(36), sa.ForeignKey('erp_company_links.id'), nullable=False),
    )
    op.create_table(
        'erp_document_scopes',
        sa.Column('document_id', sa.String(36), sa.ForeignKey('documents.id'), primary_key=True),
        sa.Column('connection_id', sa.String(36), sa.ForeignKey('erp_connections.id'), nullable=False),
    )


def downgrade():
    raise RuntimeError('La reversión de código conserva los vínculos ERP y sus claves.')
