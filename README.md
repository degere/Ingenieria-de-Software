# Cine Nido — Ingeniería de Software

Sistema de venta de entradas y confitería (Django + PostgreSQL en Docker).

## Puesta en marcha

```powershell
pip install -r requirements.txt
copy .env.example .env            # opcional: configura aquí el correo real (Gmail)
docker compose down -v            # solo la primera vez / para dejar la BD limpia
docker compose up -d              # PostgreSQL (BD "cine_bd", usuario postgres, clave inacap)
python manage.py migrate
python manage.py poblar_bd        # películas, salas, funciones (7 días), productos y usuarios de prueba
python manage.py runserver
```

Para volver a cargar los datos desde cero: `python manage.py poblar_bd --reset`.

Cuentas de prueba (las crea `poblar_bd`): `admin@cinenido.cl` / `Admin2026!` (panel + `/admin/`) y
`cliente@cinenido.cl` / `Cliente2026!`. Cámbialas si publicas el sistema.

## Qué hace
- Compra en 5 pasos con datos reales: función → asientos (máx. 8) → confitería (máx. 20 por producto) → pago → entradas con QR.
- Al pagar se envía un correo al correo ingresado con los datos de la entrada y el **comprobante PDF** adjunto
  (también descargable en la página de la compra). Sin `EMAIL_HOST_USER` y `EMAIL_HOST_PASSWORD` en `.env` el correo no sale a internet: se guarda como `.eml` en `correos_enviados/`.
- RUT validado (dígito verificador, máx. 8 dígitos) y teléfono de 9 dígitos, en cliente y servidor.
- Panel (`/panel/`, solo personal): resumen, ventas (anular / reenviar correo), validar QR, **reporte diario** en
  pantalla, PDF y Excel (CSV). Altas y ediciones de películas, funciones, salas, productos y usuarios: `/admin/`.

Pruebas automáticas: `python manage.py test` (requiere el PostgreSQL de Docker activo).
