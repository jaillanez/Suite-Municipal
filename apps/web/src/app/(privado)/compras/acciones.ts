'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { PedidoApi } from '@/lib/compras';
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

export async function crearPedido(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const destino = texto(datos, 'oficina_destino');
  if (!destino) return { ok: false, mensaje: 'Elegí la oficina de destino.' };
  let creado: PedidoApi;
  try {
    creado = await llamarApi<PedidoApi>(
      `${API}/pedidos`,
      enviar('POST', {
        expediente_id: texto(datos, 'expediente'),
        oficina_destino: destino,
        observaciones: texto(datos, 'observaciones'),
      }),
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
    enviar('PUT', { oficina_destino: texto(datos, 'oficina_destino'), observaciones: texto(datos, 'observaciones') }),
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

export async function asignarArticulo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const articulo = texto(datos, 'articulo');
  return ejecutar(
    `${pedido(datos)}/items/${cod(datos, 'item')}/articulo`,
    enviar('PUT', { articulo_id: articulo || null }),
    articulo ? 'Se asignó el código del artículo.' : 'Se quitó el código del artículo.',
    'No pudimos asignar el artículo.',
  );
}

/** Precios del formulario: un campo `precio_<id del ítem>` por artículo; vacío = no cotizó. */
function precios(datos: FormData): Record<string, string> {
  const salida: Record<string, string> = {};
  for (const [clave, valor] of datos.entries()) {
    if (clave.startsWith('precio_') && typeof valor === 'string') salida[clave.slice(7)] = valor.trim();
  }
  return salida;
}

export async function cargarPresupuesto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const proveedor = texto(datos, 'proveedor');
  if (!proveedor) return { ok: false, mensaje: 'Elegí el proveedor.' };
  return ejecutar(
    `${pedido(datos)}/presupuestos`,
    enviar('POST', { proveedor_id: proveedor, fecha: texto(datos, 'fecha'), precios: precios(datos) }),
    'Se cargó el presupuesto en el cuadro comparativo.',
    'No pudimos cargar el presupuesto.',
  );
}

export async function corregirPresupuesto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${pedido(datos)}/presupuestos/${cod(datos, 'presupuesto')}`,
    enviar('PUT', { fecha: texto(datos, 'fecha'), precios: precios(datos) }),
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
    enviar('POST', { elecciones, fojas }),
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

// --- Artículos y configuración -----------------------------------------------------------------

export async function crearArticulo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/articulos`,
    enviar('POST', { codigo: texto(datos, 'codigo'), descripcion: texto(datos, 'descripcion'), unidad: texto(datos, 'unidad') }),
    'Se agregó el artículo al catálogo.',
    'No pudimos agregar el artículo.',
  );
}

export async function actualizarArticulo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const activo = texto(datos, 'activo') === 'si';
  return ejecutar(
    `${API}/articulos/${cod(datos, 'id')}`,
    enviar('PUT', { descripcion: texto(datos, 'descripcion'), unidad: texto(datos, 'unidad'), activo }),
    activo ? 'Se guardó el artículo.' : 'El artículo quedó dado de baja.',
    'No pudimos guardar el artículo.',
  );
}

export async function configurar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const max = Number(texto(datos, 'max_presupuestos'));
  if (!Number.isInteger(max) || max < 1 || max > 12) {
    return { ok: false, mensaje: 'La cantidad de presupuestos va de 1 a 12.' };
  }
  return ejecutar(
    `${API}/configuracion`,
    enviar('PUT', { oficina_compras: texto(datos, 'oficina_compras'), max_presupuestos: max }),
    'Se guardó la configuración de compras.',
    'No pudimos guardar la configuración.',
  );
}
