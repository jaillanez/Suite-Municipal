'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';

import { ErrorApi, llamarApi } from '@/lib/api';
import { condicionesDeFormulario, preciosDeFormulario, type PedidoApi } from '@/lib/compras';
import { leerFojas } from '@/lib/expedientes';
import type { EstadoAccion } from '@/lib/presupuesto';

const API = '/api/v1/compras';

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

function fallo(error: unknown, generico: string): EstadoAccion {
  return { ok: false, mensaje: error instanceof ErrorApi ? error.message : generico };
}

async function ejecutar(ruta: string, init: RequestInit, exito: string, generico: string): Promise<EstadoAccion> {
  try {
    await llamarApi(ruta, init);
    revalidatePath('/compras', 'layout');
    revalidatePath('/expedientes', 'layout');
    return { ok: true, mensaje: exito };
  } catch (e) {
    return fallo(e, generico);
  }
}

const enviar = (metodo: string, cuerpo?: unknown): RequestInit => ({
  method: metodo,
  ...(cuerpo === undefined ? {} : { body: JSON.stringify(cuerpo) }),
});
const pedido = (datos: FormData) => `${API}/pedidos/${encodeURIComponent(texto(datos, 'pedido'))}`;
const cod = (datos: FormData, campo: string) => encodeURIComponent(texto(datos, campo));

// --- Pedido (la oficina que pide) --------------------------------------------------------------

/** Datos del pedido: los que no están en el formulario viajan vacíos. */
function datosPedido(datos: FormData) {
  return {
    oficina_destino: texto(datos, 'oficina_destino'),
    observaciones: texto(datos, 'observaciones'),
    justificacion: texto(datos, 'justificacion'),
    lugar_entrega: texto(datos, 'lugar_entrega'),
    valor_estimado: texto(datos, 'valor_estimado'),
    fecha_necesaria: texto(datos, 'fecha_necesaria') || null,
    rubro_id: texto(datos, 'rubro') || null,
    partida_codigo: texto(datos, 'partida') || null,
    necesidad_id: texto(datos, 'necesidad') || null,
  };
}

export async function crearPedido(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  if (!texto(datos, 'oficina_destino')) return { ok: false, mensaje: 'Elegí la oficina de destino.' };
  let creado: PedidoApi;
  try {
    creado = await llamarApi<PedidoApi>(
      `${API}/pedidos`,
      enviar('POST', { expediente_id: texto(datos, 'expediente'), ...datosPedido(datos) }),
    );
  } catch (e) {
    return fallo(e, 'No pudimos crear el pedido.');
  }
  revalidatePath('/expedientes', 'layout');
  revalidatePath('/compras', 'layout');
  redirect(`/compras/pedidos/${creado.id}`);
}

export async function actualizarPedido(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    pedido(datos),
    enviar('PUT', datosPedido(datos)),
    'Se guardaron los datos del pedido.',
    'No pudimos guardar el pedido.',
  );
}

function item(datos: FormData) {
  return { descripcion: texto(datos, 'descripcion'), cantidad: texto(datos, 'cantidad'), unidad: texto(datos, 'unidad') };
}

export async function agregarItem(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/items`,
    enviar('POST', item(datos)),
    'Se agregó el artículo al pedido.',
    'No pudimos agregar el artículo.',
  );
}

export async function actualizarItem(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/items/${cod(datos, 'item')}`,
    enviar('PUT', item(datos)),
    'Se guardó el artículo.',
    'No pudimos guardar el artículo.',
  );
}

export async function quitarItem(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/items/${cod(datos, 'item')}`,
    enviar('DELETE'),
    'Se quitó el artículo del pedido.',
    'No pudimos quitar el artículo.',
  );
}

export async function confirmarPedido(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const fojas = leerFojas(texto(datos, 'fojas'));
  if (fojas === null) return { ok: false, mensaje: 'Las fojas del pedido van de 1 a 500.' };
  return ejecutar(
    `${pedido(datos)}/confirmar`,
    enviar('POST', { fojas }),
    'Se confirmó el pedido y quedó en el expediente. Ahora dale pase a quien corresponda.',
    'No pudimos confirmar el pedido.',
  );
}

// --- Cotización (Compras) ----------------------------------------------------------------------

export async function cargarPresupuesto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const proveedor = texto(datos, 'proveedor');
  if (!proveedor) return { ok: false, mensaje: 'Elegí el proveedor.' };
  return ejecutar(
    `${pedido(datos)}/presupuestos`,
    enviar('POST', {
      proveedor_id: proveedor,
      fecha: texto(datos, 'fecha'),
      precios: preciosDeFormulario(datos),
      ...(await condicionesDeFormulario(datos)),
    }),
    'Se cargó el presupuesto en el cuadro comparativo.',
    'No pudimos cargar el presupuesto.',
  );
}

export async function corregirPresupuesto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/presupuestos/${cod(datos, 'presupuesto')}`,
    enviar('PUT', {
      fecha: texto(datos, 'fecha'),
      precios: preciosDeFormulario(datos),
      ...(await condicionesDeFormulario(datos)),
    }),
    'Se corrigió el presupuesto.',
    'No pudimos corregir el presupuesto.',
  );
}

export async function quitarPresupuesto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/presupuestos/${cod(datos, 'presupuesto')}`,
    enviar('DELETE'),
    'Se quitó el presupuesto del cuadro.',
    'No pudimos quitar el presupuesto.',
  );
}

export async function adjudicar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const fojas = leerFojas(texto(datos, 'fojas'));
  if (fojas === null) return { ok: false, mensaje: 'Las fojas del cuadro comparativo van de 1 a 500.' };
  const elecciones: Record<string, { presupuesto_id: string | null; motivo: string }> = {};
  for (const [clave, valor] of datos.entries()) {
    if (clave.startsWith('eleccion_') && typeof valor === 'string') {
      const itemId = clave.slice(9);
      elecciones[itemId] = { presupuesto_id: valor || null, motivo: texto(datos, `motivo_${itemId}`) };
    }
  }
  return ejecutar(
    `${pedido(datos)}/adjudicar`,
    enviar('POST', { elecciones, desiertos: datos.getAll('desierto').map(String), fojas }),
    'Se adjudicó y el cuadro comparativo quedó en el expediente.',
    'No pudimos adjudicar.',
  );
}

export async function reabrir(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/reabrir`,
    enviar('POST', { motivo: texto(datos, 'observacion') }),
    'Se reabrió el cuadro comparativo.',
    'No pudimos reabrir el cuadro.',
  );
}

// --- Pedido de precios (Compras) ----------------------------------------------------------------

export async function pedirPrecios(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const cierre = texto(datos, 'cierre');
  if (!cierre) return { ok: false, mensaje: 'Indicá hasta qué día y hora se reciben presupuestos.' };
  return ejecutar(
    `${pedido(datos)}/cotizacion`,
    enviar('PUT', {
      cierre,
      condiciones: texto(datos, 'condiciones'),
      proveedores: datos.getAll('proveedor').map(String),
    }),
    'Se guardó el pedido de precios.',
    'No pudimos guardar el pedido de precios.',
  );
}

const invitado = (datos: FormData) => `${pedido(datos)}/cotizacion/invitados/${cod(datos, 'invitado')}`;

export async function quitarInvitado(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(invitado(datos), enviar('DELETE'), 'Se quitó la invitación.', 'No pudimos quitar la invitación.');
}

export async function anotarNoCotiza(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${invitado(datos)}/no-cotiza`,
    enviar('POST', { motivo: texto(datos, 'observacion') }),
    'Quedó anotado que no cotiza.',
    'No pudimos anotarlo.',
  );
}

export async function mandarPorCorreo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${invitado(datos)}/correo`,
    enviar('POST'),
    'Se mandó el pedido de precios por correo.',
    'No pudimos mandar el correo.',
  );
}

/** El enlace se muestra una sola vez: el sistema no lo guarda. */
export async function generarEnlace(
  idPedido: string,
  idInvitado: string,
): Promise<{ ok: true; enlace: string } | { ok: false; mensaje: string }> {
  try {
    const r = await llamarApi<{ enlace: string }>(
      `${API}/pedidos/${encodeURIComponent(idPedido)}/cotizacion/invitados/${encodeURIComponent(idInvitado)}/enlace`,
      enviar('POST'),
    );
    return { ok: true, enlace: r.enlace };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos generar el enlace.' };
  }
}

// --- Configuración -----------------------------------------------------------------------------

export async function configurar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const max = Number(texto(datos, 'max_presupuestos'));
  if (!Number.isInteger(max) || max < 1 || max > 12) {
    return { ok: false, mensaje: 'La cantidad de presupuestos va de 1 a 12.' };
  }
  return ejecutar(
    `${API}/configuracion`,
    enviar('PUT', {
      oficina_compras: texto(datos, 'oficina_compras'),
      max_presupuestos: max,
      datos_obligatorios: datos.getAll('obligatorio').map(String),
      invitar_por_correo: datos.get('invitar_por_correo') === 'si',
    }),
    'Se guardó la configuración de compras.',
    'No pudimos guardar la configuración.',
  );
}
