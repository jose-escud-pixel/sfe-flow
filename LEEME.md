# SFe-Flow 3 — PostgreSQL

Aplicación para el Ubuntu 24.04 de SFe-Flow, IP 192.100.101.24. Arandu sigue siendo tu ERP: no se instala ni se modifica su base. Esta entrega reemplaza la aplicación de demostración por almacenamiento persistente y autenticación real.

## Instalar sobre el servidor ya preparado

Tu reporte confirmó PostgreSQL 18, base y usuario `sfeflow`, Apache y `/etc/sfe-flow/database.env`. No vuelvas a ejecutar los instaladores de MongoDB, kernel o Arandu. `preparar-sfe-flow.sh` queda incluido solo como referencia de la preparación anterior.

Copiá el paquete al Ubuntu y ejecutá:

```bash
tar -xzf SFe-Flow-PostgreSQL-v3.tar.gz
cd SFe-Flow-PostgreSQL
sudo bash scripts/instalar-aplicacion.sh
sudo sfe-flow-manager.sh admin
```

El último comando pide nombre, correo y contraseña por consola. No hay contraseña predeterminada. Abrí `http://192.100.101.24` e ingresá con la cuenta creada. Conservá esta carpeta extraída: es el origen de las próximas actualizaciones.

El instalador exige Ubuntu 24.04 y la preparación previa; guarda Apache, verifica la base, instala un entorno Python por versión, ejecuta pruebas en un esquema temporal PostgreSQL, respalda la base antes de migrar y configura systemd y Apache. Se detiene si hay otro sitio activo distinto del predeterminado. PostgreSQL y el backend permanecen locales; Apache publica el panel por el puerto 80.

No configura DNS, HTTPS, router ni firewall. El acceso desde otras redes requiere que exista ruta hacia la IP y que la red permita el puerto 80. Para usar credenciales reales desde Internet, primero configuraremos dominio y HTTPS; esta primera instalación por HTTP es para preparación en una red controlada.

## Alcance de esta versión

Incluye empresas, usuarios y permisos por empresa, sesiones, claves API por empresa, recepción persistente de documentos, prevención de duplicados, tablero con datos reales y auditoría de operaciones. Contraseñas con Argon2; certificado, CSC y SMTP cifrados con una clave local. Certificados PFX: comprueba formato, clave privada y vigencia, sin afirmar habilitación DNIT.

**No emite facturas fiscales.** No genera CDC, XML firmado, KuDE, envíos SOAP, cancelaciones ni respuestas de aprobación. Los documentos recibidos quedan `PENDIENTE_VALIDACION`; `PRODUCCION` se rechaza. SMTP se guarda, pero todavía no envía correo. No existe un interruptor para activar producción: falta desarrollar y validar esa etapa con homologación, certificado y CSC. No se incorporan certificados ni datos del ZIP original.

Administrador: gestiona todas las empresas, usuarios y claves. Operador y consulta: en esta etapa ambos consultan solamente empresas y documentos asignados. La recepción se realiza mediante una clave API específica de empresa. La futura emisión requerirá permisos y flujos adicionales.

## Menú desde cualquier carpeta

```bash
sudo sfe-flow-manager.sh
```

Ofrece estado, últimos logs, iniciar, reiniciar, actualizar código, respaldo completo, ver respaldos, crear administrador, restablecer contraseña, volver al código anterior e información.

```bash
sudo sfe-flow-manager.sh estado
sudo sfe-flow-manager.sh logs
sudo sfe-flow-manager.sh actualizar
sudo sfe-flow-manager.sh backup
sudo sfe-flow-manager.sh volver
sudo sfe-flow-manager.sh info
```

Para actualizar, modificá el código en la carpeta de origen (visible en `info`) y ejecutá `actualizar`. Copia frontend y backend a una versión nueva, instala dependencias, verifica Python y ejecuta las pruebas PostgreSQL antes de activarla. No requiere `npm build`: esta interfaz usa HTML, CSS y JavaScript sin compilador Node. Los cambios de esquema se bloquean para preparar una migración específica. El comando no descarga GitHub automáticamente y no cambia Apache/systemd; esos cambios necesitan un despliegue específico. No edites `/opt/sfe-flow/current` directamente.

`volver` cambia el código a la versión anterior compatible; no revierte datos ni elimina documentos. No debe usarse para deshacer operaciones de negocio.

## Integración con Arandu

Registrá una empresa y su timbrado. En Integración ERP generá una clave para esa empresa y guardala al mostrarla: solo se presenta completa una vez. El contrato de recepción está en [API.md](API.md). Arandu debe interpretar HTTP 202 como recepción pendiente, **nunca como aprobación fiscal**. Todavía no se modificó el código de Arandu para consumir esta API.

## Respaldos y recuperación

Los respaldos completos quedan en `/var/backups/sfe-flow`, privados para root. Incluyen `database.dump`, `database.env`, `app.env` y la ruta de la versión. `app.env` contiene la clave de cifrado: sin ella no se pueden recuperar certificados ni secretos. Guardá copia privada fuera del servidor. El respaldo no incluye el código: conservá también este paquete y las versiones instaladas.

La restauración de datos es deliberadamente manual: detener SFe-Flow, guardar el estado actual, extraer el respaldo en una carpeta privada, revisar `pg_restore --list`, restaurar en una base vacía de recuperación con propietario `sfeflow`, probar con la versión correspondiente y recién entonces sustituir la base y configuración activas. No usar `--clean` sobre la base activa sin un procedimiento de recuperación revisado. El menú no borra ni restaura automáticamente datos.

## Rutas y diagnóstico

- Código por versión: `/opt/sfe-flow/releases`; activo: `/opt/sfe-flow/current`.
- Configuración privada: `/etc/sfe-flow/database.env` y `/etc/sfe-flow/app.env`.
- Servicio: `sfe-flow.service`; backend: `127.0.0.1:8092`.
- Apache: `/etc/apache2/sites-available/sfe-flow.conf`.
- Menú: `/usr/local/sbin/sfe-flow-manager.sh`.

Si falla la instalación, enviá la salida del error y `sudo journalctl -u sfe-flow -n 100 --no-pager`. No compartas archivos `.env`, respaldos, claves, contraseñas ni certificados. Un intento interrumpido puede reintentarse con el mismo instalador; una instalación finalizada se administra con el menú.

## Verificación realizada

11 pruebas funcionales pasan localmente con SQLite aislado; la prueba adicional de concurrencia requiere PostgreSQL y se ejecuta en el Ubuntu durante instalación/actualización. Verificados sintaxis Bash/JavaScript, importación Python y acceso visual al panel. La instalación completa y los permisos systemd deben confirmarse con el resultado de tu servidor; no se afirma que ya esté instalada allí.

Pruebas manuales de desarrollo (entorno virtual con requirements instalados): `python scripts/comprobar.py`. No ejecutar el archivo de pruebas directamente contra una base operativa.
