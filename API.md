# Recepción desde Arandu — versión 3

Esta API recibe datos para preparación. No emite ni aprueba documentos fiscales.

## Enviar un documento

`POST /api/v1/erp/facturas/emitir?ruc_emisor=80012345&ambiente=HOMOLOGACION`

Cabeceras:

```text
Authorization: Bearer CLAVE_DE_LA_EMPRESA
Idempotency-Key: arandu-factura-0000001
Content-Type: application/json
```

Ejemplo del cuerpo (datos ficticios):

```json
{
  "numero_documento": 1,
  "cliente_ruc": "1234567",
  "cliente_dv": "1",
  "cliente_razon_social": "Cliente de prueba",
  "fecha_emision": "2026-11-08",
  "items": [
    {
      "codigo": "P1",
      "descripcion": "Producto de prueba",
      "cantidad": "2",
      "precio_unitario": "12500.50",
      "tasa_iva": 10
    }
  ]
}
```

El RUC emisor debe corresponder a la clave API, con empresa activa y timbrado configurado. Los datos de establecimiento y punto se toman de esa empresa y se guardan junto al documento. Las cantidades y precios se transmiten como cadenas decimales para evitar pérdida de precisión. El importe es la suma de cantidad por precio; todavía no constituye cálculo fiscal validado de IVA.

HTTP 202 significa recepción. La respuesta incluye el identificador, estado `PENDIENTE_VALIDACION`, `sent_to_sifen: false` y `cdc: null`. Guardá el identificador en Arandu y mostrá el estado pendiente. Nunca marcar la factura aprobada solamente por recibir HTTP 202.

La clave de idempotencia debe tener entre 8 y 128 caracteres y mantenerse igual en los reintentos de la misma operación. Repetir clave y datos devuelve el mismo documento; reutilizarla con otros datos devuelve 409. Otra clave con el mismo número fiscal también se rechaza. Tras un timeout, reintentá con la misma clave.

## Consultar

`GET /api/v1/erp/documentos/ID_DEL_DOCUMENTO`

Usa la misma cabecera Authorization. Solo permite consultar documentos de la empresa asociada a la clave. Revocar una clave corta su acceso sin borrar documentos.

## Errores

- 401/403: acceso inválido o no autorizado.
- 404: recurso inexistente o fuera del alcance permitido.
- 409: conflicto de duplicado, configuración necesaria o producción deshabilitada.
- 422: datos inválidos; revisar el detalle devuelto.

El contrato usa campos estrictos: no acepta propiedades desconocidas. Esta versión cubre el formato mínimo documentado; todavía no incluye notas de crédito, moneda extranjera ni todo el esquema fiscal SIFEN.
