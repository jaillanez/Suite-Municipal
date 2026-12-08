-- Datos de DEMOSTRACIÓN para probar 1908 (desarrollo y entorno de PRUEBAS del servidor).
-- Todo es FICTICIO y está marcado con «DEMO»: proveedores con CUIT inventados, una cuenta
-- bancaria inventada y el CUIT de agente inventado.
-- NO usar en producción. Se puede correr más de una vez: no repite nada.
--
--   Mac: psql -d municipal < datos-demo.sql   ·   Servidor: ver docs/servidor-pruebas.md
--
-- Las oficinas (INT, SHAC, COMP, SUM, CONT, AUD, LEG, TES, EDU...) y las partidas con su crédito
-- ya las cargan las migraciones. Acá solo se suman personas de prueba a las oficinas y lo mínimo
-- para recorrer el circuito de compra hasta el pago, la caja y los bancos.

BEGIN;

-- admin.prueba integra TODAS las oficinas: con un solo ingreso se recorre el circuito completo.
INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por)
SELECT gen_random_uuid(), o.codigo, 'admin.prueba@rivadavia.test', 'Administración De Prueba', true, now(), 'DEMO'
FROM expedientes.oficina o
WHERE NOT EXISTS (
  SELECT 1 FROM expedientes.integrante i
  WHERE i.oficina_codigo = o.codigo AND i.email = 'admin.prueba@rivadavia.test');

-- Cada usuario de prueba en su oficina, para probar también por persona.
INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por)
SELECT gen_random_uuid(), v.oficina, v.email, v.nombre, true, now(), 'DEMO'
FROM (VALUES
  ('EDU',  'usuario.prueba@rivadavia.test',  'Usuario De Prueba'),
  ('COMP', 'compras.prueba@rivadavia.test',  'Compras De Prueba'),
  ('CONT', 'contador.prueba@rivadavia.test', 'Contadora De Prueba'),
  ('SHAC', 'hacienda.prueba@rivadavia.test', 'Hacienda De Prueba'),
  ('SUM',  'revisor.prueba@rivadavia.test',  'Revisora De Prueba')
) AS v(oficina, email, nombre)
WHERE EXISTS (SELECT 1 FROM expedientes.oficina o WHERE o.codigo = v.oficina)
  AND NOT EXISTS (
    SELECT 1 FROM expedientes.integrante i WHERE i.oficina_codigo = v.oficina AND i.email = v.email);

-- Tres proveedores ficticios ya inscriptos (CUIT inventados, correos de dominio de prueba).
INSERT INTO proveedores.proveedor (id, cuit, razon_social, nombre_fantasia, domicilio_fiscal, localidad,
  provincia, codigo_postal, telefono, email, condicion_iva, ingresos_brutos, estado, presentada_en,
  actualizado_en, enlace_hash, enlace_vence_en)
SELECT gen_random_uuid(), v.cuit, v.razon, '', 'Calle Ficticia 123', 'Rivadavia', 'San Juan', '5400',
  '0000000000', v.mail, 'Responsable inscripto', '0000000', 'inscripto', now(), now(),
  md5(v.cuit) || md5('demo' || v.cuit), now()
FROM (VALUES
  ('30999999101', 'DEMO Librería El Cuaderno S.R.L.', 'cuaderno@demo.test'),
  ('30999999102', 'DEMO Papelera Cuyo S.A.',          'papelera@demo.test'),
  ('30999999103', 'DEMO Distribuidora Andina S.A.',   'andina@demo.test')
) AS v(cuit, razon, mail)
WHERE NOT EXISTS (SELECT 1 FROM proveedores.proveedor p WHERE p.cuit = v.cuit);

-- Retenciones: desde la migración 0022 el sistema trae las reales (Ingresos Brutos y Ganancias con
-- los valores de la normativa). Las «DEMO» que cargaban versiones anteriores de este archivo se
-- desactivan (no se borran) para no tener dos de cada una.
UPDATE tesoreria.tipo_retencion SET activa = false, actualizado_en = now(), actualizado_por = 'DEMO'
WHERE nombre IN ('DEMO Ingresos Brutos', 'DEMO Ganancias') AND activa;

-- CUIT de agente de retención inventado, solo si todavía no se cargó uno.
UPDATE tesoreria.configuracion
SET cuit_agente = '30999999997', inscripcion_agente = 'DEMO-0001', actualizado_en = now(), actualizado_por = 'DEMO'
WHERE id = 1 AND cuit_agente = '';

-- Una cuenta bancaria inventada.
INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por)
SELECT gen_random_uuid(), 'Banco San Juan', '999001/9', 'DEMO Rentas generales', true, now(), 'DEMO'
WHERE NOT EXISTS (SELECT 1 FROM tesoreria.cuenta c WHERE c.numero = '999001/9');

-- Una caja y dos conceptos de cobro.
INSERT INTO caja.caja (id, nombre, activa, actualizado_en, actualizado_por)
SELECT gen_random_uuid(), 'DEMO Caja 1', true, now(), 'DEMO'
WHERE NOT EXISTS (SELECT 1 FROM caja.caja WHERE nombre = 'DEMO Caja 1');

INSERT INTO caja.concepto (id, nombre, activo, actualizado_en, actualizado_por)
SELECT gen_random_uuid(), v.nombre, true, now(), 'DEMO'
FROM (VALUES ('DEMO Tasa por inspección de comercios'), ('DEMO Derecho de cementerio')) AS v(nombre)
WHERE NOT EXISTS (SELECT 1 FROM caja.concepto c WHERE c.nombre = v.nombre);

COMMIT;
