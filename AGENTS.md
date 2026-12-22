# Instrucciones para trabajar en este repositorio

- Idioma: código, comentarios, mensajes y documentación en castellano rioplatense.
- No inventar reglas de negocio, campos ni opciones. Si falta un dato, dejarlo pendiente y preguntar.
- Importes: siempre `Decimal` con `municipal.shared.domain.dinero.importe`; en la base `NUMERIC(18, 2)`
  (`municipal.shared.infrastructure.tipos.Importe`). Nunca `float`.
- Fechas: instantes en `timestamptz` (UTC); fechas calendario con los helpers de
  `municipal.shared.domain.tiempo` y la zona `America/Argentina/San_Juan`. Formato visible dd/mm/aaaa.
- Formularios: usar `CampoFecha`, `CampoHora`, `CampoFechaHora`, `CampoMes` y `CampoArchivo`
  (`apps/web/src/components`), nunca `type="date"` ni `type="file"` sueltos: el navegador los muestra en
  el idioma del equipo (en inglés, mes/día/año). ESLint lo controla.
- Cada módulo tiene su esquema de PostgreSQL y sus carpetas `domain`, `application`, `infrastructure`.
  El dominio no importa SQLAlchemy ni FastAPI.
- Toda acción que cambie datos registra un evento con `registrar_evento`, en la misma transacción.
- Permisos en el backend siempre; ocultar un botón no es control de acceso.
- Errores al usuario: mensaje comprensible y `codigo_error`; el detalle técnico solo en el log.
- Nunca loguear contraseñas, tokens, CUIT, DNI ni CBU.
- Cambios de esquema solo por migración Alembic, con `downgrade` probado.
- Trabajar en ramas; `main` no se modifica directo. Nada se despliega a producción sin autorización.
