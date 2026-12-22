'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import { leerFojas } from '@/lib/expedientes';
import type { EstadoAccion } from '@/lib/presupuesto';

const API = '/api/v1/gasto';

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
    revalidatePath('/gasto', 'layout');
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

// --- Pasos del trámite -------------------------------------------------------------------------

export async function emitirPreventiva(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas de la preventiva van de 1 a 500.' };
  const forma = texto(datos, 'forma');
  if (!forma) return { ok: false, mensaje: 'Elegí la forma de contratación.' };
  const lineas: { partida: string; importe: string }[] = [];
  for (const [clave, valor] of datos.entries()) {
    if (clave.startsWith('partida_') && typeof valor === 'string' && valor.trim()) {
      lineas.push({ partida: valor.trim(), importe: texto(datos, `importe_${clave.slice(8)}`) });
    }
  }
  if (lineas.length === 0) return { ok: false, mensaje: 'Elegí la partida.' };
  return ejecutar(
    `${pedido(datos)}/preventiva`,
    'POST',
    { forma_id: forma, lineas, fojas: f },
    'Se emitió la preventiva y quedó en el expediente. Ahora dale pase a la Secretaría de Hacienda.',
    'No pudimos emitir la preventiva.',
  );
}

export async function anularPreventiva(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/anular`,
    'POST',
    { motivo: texto(datos, 'observacion') },
    'Se anuló la preventiva y se liberó el saldo.',
    'No pudimos anular la preventiva.',
  );
}

export async function darFactibilidad(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos, 0);
  if (f === null) return { ok: false, mensaje: 'Las fojas van de 0 a 500.' };
  return ejecutar(
    `${pedido(datos)}/factibilidad`,
    'POST',
    { fojas: f },
    'Se dio la factibilidad financiera. Ahora dale pase a Auditoría.',
    'No pudimos registrar la factibilidad.',
  );
}

export async function intervenir(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas de la intervención van de 1 a 500.' };
  const resultado = texto(datos, 'resultado');
  if (!resultado) return { ok: false, mensaje: 'Elegí el dictamen de la intervención.' };
  return ejecutar(
    `${pedido(datos)}/intervencion`,
    'POST',
    { resultado, observaciones: texto(datos, 'observaciones'), fojas: f },
    resultado === 'observada'
      ? 'Se registró la intervención observada. El trámite vuelve a corregirse.'
      : 'Se registró la intervención. Ahora dale pase a Asesoría Letrada.',
    'No pudimos registrar la intervención.',
  );
}

export async function dictaminar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas del dictamen van de 1 a 500.' };
  const conforme = texto(datos, 'conforme');
  if (conforme !== 'si' && conforme !== 'no') return { ok: false, mensaje: 'Indicá si corresponde continuar.' };
  return ejecutar(
    `${pedido(datos)}/dictamen`,
    'POST',
    { conforme: conforme === 'si', texto: texto(datos, 'texto'), fojas: f },
    conforme === 'si'
      ? 'Se registró el dictamen. Ahora dale pase a Intendencia para el decreto.'
      : 'Se registró el dictamen: no corresponde continuar.',
    'No pudimos registrar el dictamen.',
  );
}

export async function registrarDecreto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas del decreto van de 1 a 500.' };
  const numero = Number(texto(datos, 'numero'));
  if (!Number.isInteger(numero) || numero < 1) return { ok: false, mensaje: 'Escribí el número de decreto.' };
  return ejecutar(
    `${pedido(datos)}/decreto`,
    'POST',
    { numero, fecha: texto(datos, 'fecha'), fojas: f },
    'Se registró el decreto: el gasto quedó autorizado.',
    'No pudimos registrar el decreto.',
  );
}

// --- Después del decreto: orden de compra, entregas, factura y compromiso -----------------------------------------

export async function emitirOrdenCompra(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas de la orden de compra van de 1 a 500.' };
  const mensual = texto(datos, 'modalidad') === 'mensual';
  const meses = Number(texto(datos, 'meses'));
  if (mensual && !Number.isInteger(meses)) return { ok: false, mensaje: 'Escribí cuántos meses dura el servicio.' };
  return ejecutar(
    `${pedido(datos)}/ordenes-compra`,
    'POST',
    {
      proveedor_id: texto(datos, 'proveedor'),
      modalidad: mensual ? 'mensual' : 'entrega',
      meses: mensual ? meses : null,
      primer_vencimiento: mensual ? texto(datos, 'primer_vencimiento') || null : null,
      plazo_entrega: texto(datos, 'plazo_entrega'),
      entregar_antes: mensual ? null : texto(datos, 'entregar_antes') || null,
      lugar_entrega: texto(datos, 'lugar_entrega'),
      forma_pago: texto(datos, 'forma_pago'),
      observaciones: texto(datos, 'observaciones'),
      fojas: f,
    },
    'Se hizo la orden de compra y quedó en el expediente. Descargala para mandársela al proveedor y dale pase a Suministro.',
    'No pudimos hacer la orden de compra.',
  );
}

const orden = (datos: FormData) => `${pedido(datos)}/ordenes-compra/${encodeURIComponent(texto(datos, 'orden'))}`;

export async function anularOrdenCompra(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${orden(datos)}/anular`,
    'POST',
    { motivo: texto(datos, 'observacion') },
    'Se anuló la orden de compra. Ya se puede hacer de nuevo.',
    'No pudimos anular la orden de compra.',
  );
}

export async function cerrarOrdenCompra(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const cerrar = texto(datos, 'cerrar') === 'si';
  return ejecutar(
    `${orden(datos)}/cierre`,
    'POST',
    { cerrar, motivo: texto(datos, 'observacion') },
    cerrar ? 'La orden quedó cerrada con lo entregado.' : 'La orden volvió a esperar lo que falta entregar.',
    'No pudimos cambiar la orden de compra.',
  );
}

/** Junta los campos `<campo>_<renglón>` del formulario por renglón. */
function porRenglon(datos: FormData, campo: string): string[] {
  return [...datos.keys()].filter((k) => k.startsWith(`${campo}_`)).map((k) => k.slice(campo.length + 1));
}

export async function registrarRemito(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas del remito van de 1 a 500.' };
  return ejecutar(
    `${pedido(datos)}/remitos`,
    'POST',
    {
      orden_id: texto(datos, 'orden'),
      numero: texto(datos, 'numero'),
      fecha: texto(datos, 'fecha'),
      vencimiento_id: texto(datos, 'vencimiento') || null,
      lineas: porRenglon(datos, 'recibido')
        .map((id) => ({
          linea_id: id,
          cantidad: texto(datos, `recibido_${id}`),
          rechazada: texto(datos, `rechazado_${id}`),
          motivo_rechazo: texto(datos, `motivo_${id}`),
        }))
        .filter((l) => l.cantidad || l.rechazada || l.motivo_rechazo),
      observaciones: texto(datos, 'observaciones'),
      fojas: f,
    },
    'Se registró la entrega en el expediente. Ahora dale pase a Compras para la factura.',
    'No pudimos registrar la entrega.',
  );
}

export async function anularRemito(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/remitos/${encodeURIComponent(texto(datos, 'remito'))}/anular`,
    'POST',
    { motivo: texto(datos, 'observacion') },
    'Se anuló el remito. Ya se puede cargar de nuevo.',
    'No pudimos anular el remito.',
  );
}

export async function registrarFactura(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas de la factura van de 1 a 500.' };
  const remitos = datos.getAll('remito').map(String);
  if (remitos.length === 0) return { ok: false, mensaje: 'Marcá qué entregas cubre la factura.' };
  const tipo = texto(datos, 'tipo');
  if (!tipo) return { ok: false, mensaje: 'Elegí el tipo de factura.' };
  const puntoVenta = Number(texto(datos, 'punto_venta'));
  const numero = Number(texto(datos, 'numero'));
  if (!Number.isInteger(puntoVenta) || puntoVenta < 1)
    return { ok: false, mensaje: 'Escribí el punto de venta (por ejemplo, 00003).' };
  if (!Number.isInteger(numero) || numero < 1)
    return { ok: false, mensaje: 'Escribí el número de factura (por ejemplo, 00001509).' };
  return ejecutar(
    `${pedido(datos)}/facturas`,
    'POST',
    {
      orden_id: texto(datos, 'orden'),
      remitos,
      lineas: porRenglon(datos, 'cantidad').map((id) => ({
        linea_id: id,
        cantidad: texto(datos, `cantidad_${id}`),
        precio: texto(datos, `precio_${id}`),
      })),
      tipo,
      punto_venta: puntoVenta,
      numero,
      fecha: texto(datos, 'fecha'),
      importe: texto(datos, 'importe'),
      cae: texto(datos, 'cae'),
      fojas: f,
    },
    'La factura coincide con la orden y con lo recibido: quedó en el expediente. Ahora dale pase a Contaduría.',
    'No pudimos registrar la factura.',
  );
}

export async function anularFactura(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/facturas/${encodeURIComponent(texto(datos, 'factura'))}/anular`,
    'POST',
    { motivo: texto(datos, 'observacion') },
    'Se anuló la factura. Ya se puede cargar de nuevo.',
    'No pudimos anular la factura.',
  );
}

export async function emitirCompromiso(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const f = fojas(datos);
  if (f === null) return { ok: false, mensaje: 'Las fojas del compromiso van de 1 a 500.' };
  return ejecutar(
    `${pedido(datos)}/compromiso`,
    'POST',
    { fojas: f },
    'Se emitió el compromiso de gastos: el expediente queda listo para la orden de pago.',
    'No pudimos emitir el compromiso.',
  );
}

// --- Saldos, numeración y configuración --------------------------------------------------------

export async function fijarAfectado(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/saldos/${encodeURIComponent(texto(datos, 'partida'))}/afectado`,
    'PUT',
    { anio: Number(texto(datos, 'anio')), importe: texto(datos, 'importe') },
    'Se guardó lo afectado antes del sistema.',
    'No pudimos guardar el importe.',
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

export async function configurar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const campos = [
    'oficina_contaduria',
    'oficina_hacienda',
    'oficina_auditoria',
    'oficina_legal',
    'oficina_intendencia',
    'oficina_suministro',
  ];
  return ejecutar(
    `${API}/configuracion`,
    'PUT',
    Object.fromEntries(campos.map((c) => [c, texto(datos, c)])),
    'Se guardó qué oficina hace cada paso.',
    'No pudimos guardar la configuración.',
  );
}

export async function crearForma(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/formas`,
    'POST',
    { nombre: texto(datos, 'nombre') },
    'Se agregó la forma de contratación.',
    'No pudimos agregar la forma de contratación.',
  );
}

export async function actualizarForma(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const activa = texto(datos, 'activa') === 'si';
  return ejecutar(
    `${API}/formas/${encodeURIComponent(texto(datos, 'id'))}`,
    'PUT',
    { nombre: texto(datos, 'nombre'), activa },
    activa ? 'Se guardó la forma de contratación.' : 'La forma de contratación quedó dada de baja.',
    'No pudimos guardar la forma de contratación.',
  );
}
