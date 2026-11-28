from sqlalchemy import Boolean, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base
from .models import uid


class ERPConnection(Base):
    __tablename__ = 'erp_connections'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    target: Mapped[str] = mapped_column(String(63))
    credentials: Mapped[bytes] = mapped_column(LargeBinary)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ERPCompany(Base):
    __tablename__ = 'erp_company_links'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    connection_id: Mapped[str] = mapped_column(ForeignKey('erp_connections.id'))
    company_id: Mapped[str] = mapped_column(ForeignKey('companies.id'))
    external_id: Mapped[str] = mapped_column(String(100))
    __table_args__ = (
        UniqueConstraint('connection_id', 'company_id', name='uq_erp_link_company'),
        UniqueConstraint('connection_id', 'external_id', name='uq_erp_link_external'),
    )


class ERPKeyScope(Base):
    __tablename__ = 'erp_key_scopes'
    key_id: Mapped[str] = mapped_column(ForeignKey('api_keys.id'), primary_key=True)
    link_id: Mapped[str] = mapped_column(ForeignKey('erp_company_links.id'))


class ERPDocumentScope(Base):
    __tablename__ = 'erp_document_scopes'
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'), primary_key=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey('erp_connections.id'))
