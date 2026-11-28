from datetime import date
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class Login(StrictModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)
    @field_validator('password', mode='before')
    @classmethod
    def keep_password(cls, v): return v
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

class CompanyInput(StrictModel):
    ruc: str = Field(pattern=r'^\d{5,8}$')
    dv: str = Field(pattern=r'^\d$')
    name: str = Field(min_length=2, max_length=200)
    active: bool = True
    address: str = Field(default='', max_length=250)
    email: str = Field(default='', max_length=254)
    phone: str = Field(default='', max_length=40)
    timbrado: str = Field(default='', pattern=r'^(\d{8})?$')
    establecimiento: str = Field(default='001', pattern=r'^\d{3}$')
    punto_expedicion: str = Field(default='001', pattern=r'^\d{3}$')
    fecha_inicio_timbrado: date | None = None

class UserInput(StrictModel):
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    name: str = Field(min_length=2, max_length=120)
    role: Literal['admin','operator','viewer'] = 'viewer'
    active: bool = True
    password: str | None = Field(default=None, min_length=12, max_length=200)
    company_ids: list[str] = Field(default_factory=list, max_length=200)
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

class KeyInput(StrictModel):
    company_id: str
    name: str = Field(min_length=2, max_length=100)

class SmtpInput(StrictModel):
    host: str = Field(min_length=3, max_length=253, pattern=r'^[A-Za-z0-9.-]+$')
    port: Literal[465,587] = 587
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(default='', max_length=300)
    sender: str = Field(min_length=3, max_length=254)

class FiscalSecrets(StrictModel):
    id_csc: str = Field(pattern=r'^\d{4}$')
    csc: str = Field(min_length=8, max_length=128)

class Item(StrictModel):
    codigo: str = Field(min_length=1, max_length=50)
    descripcion: str = Field(min_length=1, max_length=250)
    cantidad: Decimal = Field(gt=0, le=100000000, max_digits=16, decimal_places=6)
    precio_unitario: Decimal = Field(ge=0, le=1000000000000, max_digits=19, decimal_places=6)
    tasa_iva: Literal[0,5,10]

class InvoiceInput(StrictModel):
    numero_documento: int = Field(ge=1, le=9999999, strict=True)
    cliente_ruc: str = Field(pattern=r'^\d{3,8}$')
    cliente_dv: str = Field(pattern=r'^\d$')
    cliente_razon_social: str = Field(min_length=2, max_length=200)
    fecha_emision: date
    items: list[Item] = Field(min_length=1, max_length=1000)
