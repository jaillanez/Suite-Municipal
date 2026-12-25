'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import {
  API_COMERCIO,
  coordenada,
  type CandidatasApi,
  type ComercioFilaApi,
  type PadronApi,
  type RutaApi,
  type TramoApi,
} from '@/lib/comercio';
import type { EstadoAccion } from '@/lib/presupuesto';

const MAX_FOTO = 6 * 1024 * 1024;

const texto = (datos: FormData, campo: string) => String(datos.get(campo) ?? '').trim();
const id = (datos: FormData, campo: string) => encodeURIComponent(texto(datos, campo));

export type Lectura<T> = { ok: true; datos: T } | { ok: false; mensaje: string };

async function pedir<T>(ruta: string, generico: string, init?: RequestInit): Promise<Lectura<T>> {
  try {
    return { ok: true, datos: await llamarApi<T>(`${API_COMERCIO}${ruta}`, init) };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : generico };
  }
}

async function guardar(
  ruta: string,
  metodo: string,
  cuerpo: unknown,
  exito: string,
  generico: string,
): Promise<EstadoAccion> {
  const r = await pedir(ruta, generico, {
    method: metodo,
    body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
  });
  if (!r.ok) return r;
  revalidatePath('/comercio', 'layout');
  revalidatePath('/habilitaciones', 'layout');
  return { ok: true, mensaje: exito };
}

// --- Padrón ------------------------------------------------------------------------------------

export async function editarComercio(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const [lat, lon] = [coordenada(texto(datos, 'latitud')), coordenada(texto(datos, 'longitud'))];
  if (Number.isNaN(lat) || Number.isNaN(lon)) return { ok: false, mensaje: 'Revisá la latitud y la longitud.' };
  const campos: Record<string, string> = {};
  for (const [clave, valor] of datos.entries()) {
    if (clave.startsWith('dato:') && typeof valor === 'string') campos[clave.slice(5)] = valor.trim();
  }
  return guardar(
    `/padron/${id(datos, 'comercio')}`,
    'PUT',
    { version: Number(texto(datos, 'version')), datos: campos, lat, lon },
    'Comercio modificado.',
    'No pudimos guardar los cambios.',
  );
}

export async function anotarComercio(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    `/padron/${id(datos, 'comercio')}/notas`,
    'POST',
    { texto: texto(datos, 'texto') },
    'Nota agregada.',
    'No pudimos guardar la nota.',
  );
}

export async function agregarFoto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const foto = datos.get('foto');
  if (!(foto instanceof File) || foto.size === 0) return { ok: false, mensaje: 'Elegí una foto.' };
  if (foto.size > MAX_FOTO) return { ok: false, mensaje: 'La foto supera 6 MB.' };
  return guardar(
    `/padron/${id(datos, 'comercio')}/fotos`,
    'POST',
    { contenido_base64: Buffer.from(await foto.arrayBuffer()).toString('base64') },
    'Foto agregada.',
    'No pudimos guardar la foto.',
  );
}

export async function quitarFoto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    `/padron/${id(datos, 'comercio')}/fotos/${id(datos, 'foto')}`,
    'DELETE',
    undefined,
    'Foto quitada.',
    'No pudimos quitar la foto.',
  );
}

export interface FiltrosPadron {
  q: string;
  rubro: string;
  localidad: string;
  revisar_domicilio: boolean;
  investigado: boolean | null;
  posibles: boolean | null;
  pagina: number;
}

export async function buscarPadron(filtros: Partial<FiltrosPadron>): Promise<Lectura<PadronApi>> {
  return pedir('/padron/buscar', 'No pudimos buscar.', { method: 'POST', body: JSON.stringify(filtros) });
}

export async function vincularComercio(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const comercio = texto(datos, 'comercio');
  return guardar(
    `/solicitudes/${id(datos, 'solicitud')}/comercio`,
    'PUT',
    { padron_id: comercio || null },
    comercio ? 'La solicitud quedó unida al comercio del padrón.' : 'La solicitud ya no está unida al comercio.',
    'No pudimos unir la solicitud con el comercio.',
  );
}

// --- Callejero ---------------------------------------------------------------------------------

export async function guardarCalle(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const calle = texto(datos, 'calle');
  return guardar(
    calle ? `/callejero/${encodeURIComponent(calle)}` : '/callejero',
    calle ? 'PUT' : 'POST',
    {
      nombre: texto(datos, 'nombre'),
      cardinal: texto(datos, 'cardinal') || 'SIN',
      activa: calle ? datos.get('activa') === 'on' : true,
    },
    calle ? 'Calle modificada.' : 'Calle agregada.',
    'No pudimos guardar la calle.',
  );
}

export async function agregarVariante(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    `/callejero/${id(datos, 'calle')}/variantes`,
    'POST',
    { texto: texto(datos, 'texto') },
    'Nombre agregado.',
    'No pudimos agregar el nombre.',
  );
}

export async function confirmarVariante(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    `/callejero/variantes/${id(datos, 'variante')}/confirmar`,
    'POST',
    undefined,
    'Nombre confirmado.',
    'No pudimos confirmar el nombre.',
  );
}

// --- Rutas -------------------------------------------------------------------------------------

export async function pedirInspeccion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    `/${id(datos, 'habilitacion')}/pedir-inspeccion`,
    'POST',
    undefined,
    'Quedó lista para sumarla a una ruta.',
    'No pudimos mandarla a inspeccionar.',
  );
}

export async function leerCandidatas(): Promise<Lectura<CandidatasApi>> {
  return pedir('/rutas/candidatas', 'No pudimos cargar las inspecciones pedidas.');
}

export async function comerciosPorFiltro(filtro: {
  rubro: string;
  localidad: string;
  investigado: string;
  meses: string;
}): Promise<Lectura<ComercioFilaApi[]>> {
  const p = new URLSearchParams();
  if (filtro.rubro) p.set('rubro', filtro.rubro);
  if (filtro.localidad) p.set('localidad', filtro.localidad);
  if (filtro.investigado) p.set('investigado', filtro.investigado);
  if (filtro.meses) p.set('sin_visita_meses', filtro.meses);
  return pedir(`/rutas/comercios?${p}`, 'No pudimos buscar.');
}

export async function comerciosDeTramo(tramo: {
  calle: string;
  desde: string;
  hasta: string;
  radio: string;
}): Promise<Lectura<TramoApi>> {
  const p = new URLSearchParams({
    calle: tramo.calle,
    desde: tramo.desde,
    hasta: tramo.hasta,
    radio_m: tramo.radio || '0',
  });
  return pedir(`/rutas/tramo?${p}`, 'No pudimos buscar.');
}

export async function crearRuta(ruta: {
  fecha: string;
  nombre: string;
  inspector_id: string | null;
  comercios: string[];
  habilitaciones: string[];
  reclamos: string[];
}): Promise<Lectura<RutaApi>> {
  const r = await pedir<RutaApi>('/rutas', 'No pudimos crear la ruta.', { method: 'POST', body: JSON.stringify(ruta) });
  if (r.ok) revalidatePath('/comercio', 'layout');
  return r;
}

export async function ordenarRuta(ruta: string, paradas: string[]): Promise<EstadoAccion> {
  return guardar(
    `/rutas/${encodeURIComponent(ruta)}/orden`,
    'PUT',
    { paradas },
    'Orden guardado.',
    'No pudimos guardar el orden.',
  );
}

export async function asignarRuta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    `/rutas/${id(datos, 'ruta')}/inspector`,
    'PUT',
    { inspector_id: texto(datos, 'inspector') },
    'Inspector asignado.',
    'No pudimos asignar el inspector.',
  );
}

export async function cerrarRuta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(`/rutas/${id(datos, 'ruta')}/cerrar`, 'POST', undefined, 'Ruta cerrada.', 'No pudimos cerrar la ruta.');
}

export async function reabrirRuta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(`/rutas/${id(datos, 'ruta')}/reabrir`, 'POST', undefined, 'Ruta reabierta.', 'No pudimos reabrir la ruta.');
}

// --- Inspectores -------------------------------------------------------------------------------

export async function guardarInspector(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const inspector = texto(datos, 'inspector');
  return guardar(
    inspector ? `/inspectores/${encodeURIComponent(inspector)}` : '/inspectores',
    inspector ? 'PUT' : 'POST',
    {
      nombre: texto(datos, 'nombre'),
      email: texto(datos, 'email'),
      activo: inspector ? datos.get('activo') === 'on' : true,
    },
    inspector ? 'Inspector modificado.' : 'Inspector agregado.',
    'No pudimos guardar el inspector.',
  );
}

export async function anularCredencial(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    `/inspectores/${id(datos, 'inspector')}/credencial`,
    'DELETE',
    undefined,
    'Credencial anulada.',
    'No pudimos anular la credencial.',
  );
}

export async function guardarControl(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const item = texto(datos, 'item');
  return guardar(
    item ? `/control/${encodeURIComponent(item)}` : '/control',
    item ? 'PUT' : 'POST',
    {
      texto: texto(datos, 'texto'),
      orden: Number(texto(datos, 'orden') || '0'),
      activo: item ? datos.get('activo') === 'on' : true,
    },
    item ? 'Control modificado.' : 'Control agregado.',
    'No pudimos guardar el control.',
  );
}

export async function guardarDescargo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    '/descargo',
    'PUT',
    {
      oficina: texto(datos, 'oficina'),
      horario: texto(datos, 'horario'),
      contacto: texto(datos, 'contacto'),
      sin_senal_horas: Number(texto(datos, 'sin_senal_horas') || '0'),
    },
    'Datos guardados.',
    'No pudimos guardar los datos.',
  );
}
