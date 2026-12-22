'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import { leerFojas } from '@/lib/expedientes';
import type { EstadoAccion } from '@/lib/presupuesto';
import type { CalculoRetencionesApi } from '@/lib/tesoreria';

const API = '/api/v1/tesoreria';

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

async function ejecutar(
  ruta: string,
  metodo: string,
  cuerpo: unknown,
  exito: string,
  generico: string,
): Promise<EstadoAccion> {
  try {
    await llamarApi(ruta, { method: metodo, body: JSON.stringify(cuerpo) });
    revalidatePath('/tesoreria', 'layout');
    revalidatePath('/compras', 'layout');
    revalidatePath('/expedientes', 'layout');
    return { ok: true, mensaje: exito };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : generico };
  }
}

const pedido = (datos: FormData) => `${API}/pedidos/${encodeURIComponent(texto(datos, 'pedido'))}`;

function fojas(datos: FormData, minimo = 1): number | null {
  return leerFojas(texto(datos, 'fojas'), minimo);
}

/** Sobre qué compromiso se actúa: una compra con varias entregas tiene uno por cada tanda. */
const compromiso = (datos: FormData) => ({ compromiso_id: texto(datos, 'compromiso') || null });

// --- Circuito del pedido -----------------------------------------------------------------------

export async function emitirOrden(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null)
    return {
      ok: false,
      mensaje: 'Las fojas de la orden de pago van de 1 a 500.',
    };
  const medios: Record<string, string> = {};
  for (const [clave, valor] of datos.entries()) {
    if (clave.startsWith('medio_') && typeof valor === 'string') medios[clave.slice(6)] = valor;
  }
  const vencimiento = texto(datos, 'vencimiento');
  return ejecutar(
    `${pedido(datos)}/orden`,
    'POST',
    { ...compromiso(datos), medios, vencimiento: vencimiento || null, fojas: f },
    'Se emitió la orden de pago y quedó en el expediente. Imprimila para las firmas y dale pase a Auditoría.',
    'No pudimos emitir la orden de pago.',
  );
}

export async function anularOrden(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/orden/anular`,
    'POST',
    { ...compromiso(datos), motivo: texto(datos, 'observacion') },
    'Se anuló la orden de pago. Ya se puede emitir otra.',
    'No pudimos anular la orden de pago.',
  );
}

export async function intervenir(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null)
    return {
      ok: false,
      mensaje: 'Las fojas de la intervención van de 1 a 500.',
    };
  const resultado = texto(datos, 'resultado');
  if (!resultado) return { ok: false, mensaje: 'Elegí el dictamen de la intervención.' };
  return ejecutar(
    `${pedido(datos)}/intervencion`,
    'POST',
    { ...compromiso(datos), resultado, observaciones: texto(datos, 'observaciones'), fojas: f },
    resultado === 'observada'
      ? 'Se registró la intervención observada. Cuando se corrija, intervení de nuevo.'
      : 'Se registró la intervención concomitante. Ahora dale pase a Tesorería.',
    'No pudimos registrar la intervención.',
  );
}

/** Concepto y condición elegidos en cada retención (campos `concepto_<retención>` y
 *  `condicion_<retención>`); los vacíos los decide la ficha del proveedor. */
function leerElecciones(datos: FormData): Record<string, { concepto_id: string | null; condicion_id: string | null }> {
  const salida: Record<string, { concepto_id: string | null; condicion_id: string | null }> = {};
  for (const [clave, valor] of datos.entries()) {
    if (typeof valor !== 'string' || !valor) continue;
    const m = /^(concepto|condicion)_(.+)$/.exec(clave);
    if (!m) continue;
    const [, campo, tipo] = m as unknown as [string, 'concepto' | 'condicion', string];
    salida[tipo] ??= { concepto_id: null, condicion_id: null };
    salida[tipo][campo === 'concepto' ? 'concepto_id' : 'condicion_id'] = valor;
  }
  return salida;
}

export async function pagar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas del pago van de 1 a 500.' };
  const retenciones: Record<string, string> = {};
  for (const [clave, valor] of datos.entries()) {
    if (clave.startsWith('retencion_') && typeof valor === 'string') {
      retenciones[clave.slice(10)] = valor.trim() === '' ? '0' : valor.trim();
    }
  }
  const elecciones = leerElecciones(datos);
  return ejecutar(
    `${pedido(datos)}/pagos`,
    'POST',
    {
      ...compromiso(datos),
      linea_id: texto(datos, 'linea'),
      fecha: texto(datos, 'fecha'),
      medio: texto(datos, 'medio'),
      cuenta_id: texto(datos, 'cuenta'),
      comprobante: texto(datos, 'comprobante'),
      retenciones,
      motivo_ajuste: texto(datos, 'motivo_ajuste'),
      importe_sin_iva: texto(datos, 'importe_sin_iva') || null,
      elecciones,
      fojas: f,
    },
    'Se registró el pago y quedó en el expediente. Entregá los certificados de retención y pedí el recibo.',
    'No pudimos registrar el pago.',
  );
}

export async function anularPago(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/pagos/${encodeURIComponent(texto(datos, 'pago'))}/anular`,
    'POST',
    { ...compromiso(datos), motivo: texto(datos, 'observacion') },
    'Se anuló el pago y sus certificados. Ya se puede cargar de nuevo.',
    'No pudimos anular el pago.',
  );
}

export async function registrarRecibo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas del recibo van de 1 a 500.' };
  return ejecutar(
    `${pedido(datos)}/pagos/${encodeURIComponent(texto(datos, 'pago'))}/recibo`,
    'POST',
    { ...compromiso(datos), numero: texto(datos, 'numero'), fecha: texto(datos, 'fecha'), fojas: f },
    'Se agregó el recibo al expediente.',
    'No pudimos agregar el recibo.',
  );
}

// --- Configuración -----------------------------------------------------------------------------

export async function configurar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/configuracion`,
    'PUT',
    {
      oficina_tesoreria: texto(datos, 'oficina_tesoreria'),
      cuit_agente: texto(datos, 'cuit_agente'),
      inscripcion_agente: texto(datos, 'inscripcion_agente'),
    },
    'Se guardó la configuración de Tesorería.',
    'No pudimos guardar la configuración.',
  );
}

export async function guardarCuenta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const id = texto(datos, 'id');
  const activa = texto(datos, 'activa') !== 'no';
  return ejecutar(
    id ? `${API}/cuentas/${encodeURIComponent(id)}` : `${API}/cuentas`,
    id ? 'PUT' : 'POST',
    {
      banco: texto(datos, 'banco'),
      numero: texto(datos, 'numero'),
      denominacion: texto(datos, 'denominacion'),
      activa,
    },
    id ? (activa ? 'Se guardó la cuenta.' : 'La cuenta quedó dada de baja.') : 'Se agregó la cuenta.',
    'No pudimos guardar la cuenta.',
  );
}

function datosVersion(datos: FormData) {
  return {
    desde: texto(datos, 'desde'),
    hasta: texto(datos, 'hasta') || null,
    norma: texto(datos, 'norma'),
    observaciones: texto(datos, 'observaciones'),
  };
}

/** Alta de una retención con su primera versión, o cambio de nombre, organismo y estado. */
export async function guardarRetencion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const id = texto(datos, 'id');
  if (!id) {
    if (!texto(datos, 'desde')) return { ok: false, mensaje: 'Elegí desde qué fecha vale.' };
    return ejecutar(
      `${API}/retenciones/tipos`,
      'POST',
      {
        nombre: texto(datos, 'nombre'),
        organismo: texto(datos, 'organismo'),
        version: datosVersion(datos),
      },
      'Se agregó la retención con su primera versión.',
      'No pudimos guardar la retención.',
    );
  }
  const activa = texto(datos, 'activa') !== 'no';
  return ejecutar(
    `${API}/retenciones/tipos/${encodeURIComponent(id)}`,
    'PUT',
    {
      nombre: texto(datos, 'nombre'),
      organismo: texto(datos, 'organismo'),
      activa,
    },
    activa ? 'Se guardó la retención.' : 'La retención quedó dada de baja.',
    'No pudimos guardar la retención.',
  );
}

/** Versión nueva desde una fecha (cierra la anterior) o corrección de una versión. */
export async function guardarVersion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const tipo = encodeURIComponent(texto(datos, 'tipo'));
  const version = texto(datos, 'version');
  if (!texto(datos, 'desde')) return { ok: false, mensaje: 'Elegí desde qué fecha vale.' };
  return ejecutar(
    version
      ? `${API}/retenciones/tipos/${tipo}/versiones/${encodeURIComponent(version)}`
      : `${API}/retenciones/tipos/${tipo}/versiones`,
    version ? 'PUT' : 'POST',
    datosVersion(datos),
    version ? 'Se guardó la versión.' : 'Se agregó la versión. Si la anterior seguía vigente, se cerró el día antes.',
    'No pudimos guardar la versión.',
  );
}

export async function borrarVersion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/retenciones/tipos/${encodeURIComponent(texto(datos, 'tipo'))}/versiones/${encodeURIComponent(texto(datos, 'version'))}`,
    'DELETE',
    undefined,
    'Se borró la versión.',
    'No pudimos borrar la versión.',
  );
}

const tipoUrl = (datos: FormData) => `${API}/retenciones/tipos/${encodeURIComponent(texto(datos, 'tipo'))}`;

/** Alta o cambio de una condición del proveedor o de un concepto de una retención. */
export async function guardarItem(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const clase = texto(datos, 'clase') === 'concepto' ? 'conceptos' : 'condiciones';
  const id = texto(datos, 'id');
  const activo = texto(datos, 'activo') !== 'no';
  const cuerpo =
    clase === 'conceptos'
      ? {
          codigo: texto(datos, 'codigo'),
          nombre: texto(datos, 'nombre'),
          activo,
        }
      : { nombre: texto(datos, 'nombre'), activo };
  const que = clase === 'conceptos' ? 'el concepto' : 'la condición';
  return ejecutar(
    `${tipoUrl(datos)}/${clase}${id ? `/${encodeURIComponent(id)}` : ''}`,
    id ? 'PUT' : 'POST',
    cuerpo,
    `Se guardó ${que}.`,
    `No pudimos guardar ${que}.`,
  );
}

/** Regla de un concepto y una condición en una versión: alícuota o escala, mínimos, tope y base. */
export async function guardarRegla(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const modo = texto(datos, 'modo');
  const desde = datos.getAll('tramo_desde').map(String);
  const hasta = datos.getAll('tramo_hasta').map(String);
  const fijo = datos.getAll('tramo_fijo').map(String);
  const pct = datos.getAll('tramo_porcentaje').map(String);
  const tramos =
    modo === 'escala'
      ? desde.map((d, n) => ({
          desde: d.trim() || '0',
          hasta: (hasta[n] ?? '').trim() || null,
          fijo: (fijo[n] ?? '').trim() || '0',
          porcentaje: (pct[n] ?? '').trim(),
        }))
      : [];
  if (!texto(datos, 'concepto_id') || !texto(datos, 'condicion_id')) {
    return {
      ok: false,
      mensaje: 'Elegí el concepto y la condición del proveedor.',
    };
  }
  return ejecutar(
    `${tipoUrl(datos)}/versiones/${encodeURIComponent(texto(datos, 'version'))}/reglas`,
    'PUT',
    {
      concepto_id: texto(datos, 'concepto_id'),
      condicion_id: texto(datos, 'condicion_id'),
      modo,
      base: texto(datos, 'base') || 'total',
      alicuota: modo === 'alicuota' ? texto(datos, 'alicuota') : null,
      tramos,
      minimo_no_sujeto: texto(datos, 'minimo_no_sujeto') || '0',
      minimo_retencion: texto(datos, 'minimo_retencion') || '0',
      tope: texto(datos, 'tope') || null,
      acumula: texto(datos, 'acumula') !== 'no',
      base_minima: texto(datos, 'base_minima') || '0',
      umbral_mensual: texto(datos, 'umbral_mensual') || '0',
    },
    'Se guardó la regla.',
    'No pudimos guardar la regla.',
  );
}

export async function borrarRegla(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${tipoUrl(datos)}/versiones/${encodeURIComponent(texto(datos, 'version'))}/reglas/${encodeURIComponent(texto(datos, 'regla'))}`,
    'DELETE',
    undefined,
    'Se borró la regla.',
    'No pudimos borrar la regla.',
  );
}

const proveedorUrl = (datos: FormData) =>
  `${API}/retenciones/proveedores/${encodeURIComponent(texto(datos, 'proveedor'))}`;

/** Condición y concepto habitual del proveedor en una retención (vacío = se elige en cada pago). */
export async function guardarFicha(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${proveedorUrl(datos)}/fichas/${encodeURIComponent(texto(datos, 'tipo'))}`,
    'PUT',
    {
      condicion_id: texto(datos, 'condicion_id') || null,
      concepto_id: texto(datos, 'concepto_id') || null,
    },
    'Se guardó la ficha del proveedor.',
    'No pudimos guardar la ficha.',
  );
}

export async function agregarExclusion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  if (!texto(datos, 'desde')) return { ok: false, mensaje: 'Elegí desde qué fecha vale el certificado.' };
  return ejecutar(
    `${proveedorUrl(datos)}/exclusiones`,
    'POST',
    {
      tipo_id: texto(datos, 'tipo'),
      numero: texto(datos, 'numero'),
      porcentaje: texto(datos, 'porcentaje'),
      desde: texto(datos, 'desde'),
      hasta: texto(datos, 'hasta') || null,
      observaciones: texto(datos, 'observaciones'),
    },
    'Se agregó el certificado de exclusión.',
    'No pudimos agregar el certificado.',
  );
}

export async function borrarExclusion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${proveedorUrl(datos)}/exclusiones/${encodeURIComponent(texto(datos, 'exclusion'))}`,
    'DELETE',
    undefined,
    'Se borró el certificado de exclusión.',
    'No pudimos borrar el certificado.',
  );
}

export async function fijarNumeracion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const proximo = Number(texto(datos, 'proximo'));
  if (!Number.isInteger(proximo) || proximo < 1) return { ok: false, mensaje: 'Escribí el próximo número.' };
  return ejecutar(
    `${API}/numeracion`,
    'PUT',
    { tipo: texto(datos, 'tipo'), anio: Number(texto(datos, 'anio')), proximo },
    'Se guardó el próximo número.',
    'No pudimos guardar el número.',
  );
}

/** Recalcula las retenciones del pago para otra fecha o con el importe sin IVA (sin guardar nada). */
export async function recalcularRetenciones(
  pedidoId: string,
  linea: string,
  fecha: string,
  importeSinIva: string,
  elecciones: Record<string, { concepto: string; condicion: string }> = {},
): Promise<{ ok: true; calculo: CalculoRetencionesApi } | { ok: false; mensaje: string }> {
  const q = new URLSearchParams({ fecha });
  if (importeSinIva.trim()) q.set('importe_sin_iva', importeSinIva.trim());
  for (const [tipo, e] of Object.entries(elecciones)) {
    if (e.concepto || e.condicion) q.append('eleccion', `${tipo}:${e.concepto}:${e.condicion}`);
  }
  try {
    const calculo = await llamarApi<CalculoRetencionesApi>(
      `${API}/pedidos/${encodeURIComponent(pedidoId)}/lineas/${encodeURIComponent(linea)}/retenciones?${q}`,
    );
    return { ok: true, calculo };
  } catch (e) {
    return {
      ok: false,
      mensaje: e instanceof ErrorApi ? e.message : 'No pudimos calcular las retenciones.',
    };
  }
}
