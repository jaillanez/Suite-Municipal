'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';

import {
  type AjustesAntenasApi,
  type ConfiguracionAntenasApi,
  type FilaTitularApi,
  type ImportacionApi,
  leerDecimal,
  type ListaAntenasApi,
  type PropuestaApi,
  type VerAntenas,
} from '@/lib/antenas';
import { ErrorApi, llamarApi } from '@/lib/api';
import { aDecimal, type EstadoAccion } from '@/lib/presupuesto';

const ANTENAS = '/api/v1/antenas';

export type Lectura<T> = { ok: true; datos: T } | { ok: false; mensaje: string };

class DatoInvalido extends Error {}

const texto = (d: FormData, campo: string) => String(d.get(campo) ?? '').trim();
const uno = (d: FormData, campo = 'id') => encodeURIComponent(texto(d, campo));
const mensajeDe = (e: unknown) =>
  e instanceof ErrorApi || e instanceof DatoInvalido
    ? e.message
    : 'No pudimos completar la operación. Intentá de nuevo en unos minutos.';

const post = <T>(ruta: string, cuerpo: unknown = {}, method = 'POST') =>
  llamarApi<T>(`${ANTENAS}${ruta}`, { method, body: JSON.stringify(cuerpo) });

async function leer<T>(hacer: () => Promise<T>): Promise<Lectura<T>> {
  try {
    return { ok: true, datos: await hacer() };
  } catch (e) {
    return { ok: false, mensaje: mensajeDe(e) };
  }
}

async function guardar(hacer: () => Promise<unknown>, exito: string): Promise<EstadoAccion> {
  const r = await leer(hacer);
  if (!r.ok) return r;
  revalidatePath('/antenas', 'layout');
  return { ok: true, mensaje: exito };
}

/** Como `guardar`, pero va a la pantalla de lo que se creó. */
async function crear(hacer: () => Promise<{ id: string }>, ruta: string): Promise<EstadoAccion> {
  const r = await leer(hacer);
  if (!r.ok) return r;
  revalidatePath('/antenas', 'layout');
  redirect(`${ruta}/${r.datos.id}`);
}

async function archivo(f: File) {
  return { nombre: f.name, contenido_base64: Buffer.from(await f.arrayBuffer()).toString('base64') };
}

function archivosDe(d: FormData, campo: string): File[] {
  return d.getAll(campo).filter((x): x is File => x instanceof File && x.size > 0);
}

function decimal(d: FormData, campo: string, que: string): string | null {
  const n = leerDecimal(texto(d, campo));
  if (n === null) throw new DatoInvalido(`${que}: escribí un número.`);
  return n || null;
}

function plata(d: FormData, campo: string, que: string): string {
  const n = aDecimal(texto(d, campo));
  if (n === null) throw new DatoInvalido(`${que}: escribí un importe, por ejemplo 1.500.000,00.`);
  return n;
}

function entero(d: FormData, campo: string, que: string): number {
  const t = texto(d, campo);
  if (!/^\d{1,9}$/.test(t)) throw new DatoInvalido(`${que}: escribí un número entero.`);
  return Number(t);
}

// --- Contribuyentes -----------------------------------------------------------------------------

export async function buscarTitulares(q: string): Promise<Lectura<FilaTitularApi[]>> {
  return leer(() => post<FilaTitularApi[]>('/titulares/buscar', { q }));
}

const CAMPOS_TITULAR = ['cuit', 'nombre', 'domicilio', 'correo', 'telefono', 'contacto'];
const datosTitular = (d: FormData) => Object.fromEntries(CAMPOS_TITULAR.map((c) => [c, texto(d, c)]));

export async function crearTitular(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return crear(() => post('/titulares', datosTitular(d)), '/antenas/contribuyentes');
}

export async function editarTitular(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(() => post(`/titulares/${uno(d)}`, datosTitular(d), 'PUT'), 'Datos guardados.');
}

// --- Antenas ------------------------------------------------------------------------------------

export async function buscarAntenas(f: { q: string; ver: VerAntenas; pagina: number }): Promise<Lectura<ListaAntenasApi>> {
  return leer(() => post<ListaAntenasApi>('/buscar', f));
}

function datosAntena(d: FormData) {
  const tipo = texto(d, 'tipo');
  if (!texto(d, 'titular_id')) throw new DatoInvalido('Elegí el contribuyente.');
  return {
    titular_id: texto(d, 'titular_id'),
    tipo,
    lugar: tipo === 'micro' ? 'poste' : texto(d, 'lugar'),
    altura: decimal(d, 'altura', 'La altura'),
    equipos: tipo === 'micro' ? entero(d, 'equipos', 'La cantidad de equipos') : null,
    domicilio: texto(d, 'domicilio'),
    nomenclatura: texto(d, 'nomenclatura'),
    latitud: decimal(d, 'latitud', 'La latitud'),
    longitud: decimal(d, 'longitud', 'La longitud'),
    codigo_empresa: texto(d, 'codigo_empresa'),
    presupuesto: texto(d, 'presupuesto') ? plata(d, 'presupuesto', 'El presupuesto') : null,
    observaciones: texto(d, 'observaciones'),
  };
}

export async function crearAntena(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return crear(() => {
    const existente = texto(d, 'existente') === 'si';
    return post('', { ...datosAntena(d), existente, desde: existente ? texto(d, 'desde') || null : null });
  }, '/antenas');
}

export async function editarAntena(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(async () => post(`/${uno(d)}`, datosAntena(d), 'PUT'), 'Datos guardados.');
}

const conMotivo = (d: FormData) => ({ motivo: texto(d, 'observacion') });

export async function bajaAntena(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(() => post(`/${uno(d)}/baja`, conMotivo(d)), 'La antena quedó dada de baja. Su historia se conserva.');
}

export async function reactivarAntena(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(() => post(`/${uno(d)}/reactivar`), 'La antena volvió a estar activa.');
}

export async function revisarPlanilla(d: FormData): Promise<Lectura<ImportacionApi>> {
  return leer(async () => {
    const [f] = archivosDe(d, 'archivo');
    if (!f) throw new DatoInvalido('Elegí la planilla.');
    return post<ImportacionApi>('/planilla', await archivo(f));
  });
}

export async function cargarPlanilla(d: FormData): Promise<EstadoAccion> {
  return guardar(async () => {
    const [f] = archivosDe(d, 'archivo');
    if (!f) throw new DatoInvalido('Elegí la planilla.');
    await post('/planilla', { ...(await archivo(f)), guardar: true });
  }, 'Planilla cargada.');
}

export async function subirPapel(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(async () => {
    const [f] = archivosDe(d, 'archivo');
    if (!f) throw new DatoInvalido('Elegí el archivo.');
    await post(`/${uno(d)}/papeles/${uno(d, 'documento')}`, await archivo(f));
  }, 'Papel guardado.');
}

export async function registrarInspeccion(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(async () => {
    const controles = [...d.entries()]
      .filter(([k]) => k.startsWith('control:'))
      .map(([k, v]) => ({ id: k.slice('control:'.length), cumple: v === 'si' }));
    if (!texto(d, 'fecha')) throw new DatoInvalido('Escribí la fecha de la inspección.');
    await post(`/${uno(d)}/inspecciones`, {
      fecha: texto(d, 'fecha'),
      inspector: texto(d, 'inspector'),
      controles,
      observaciones: texto(d, 'observaciones'),
      subsanar_hasta: texto(d, 'subsanar_hasta') || null,
      archivos: await Promise.all(archivosDe(d, 'archivos').map(archivo)),
    });
  }, 'Inspección registrada.');
}

export async function liquidarHabilitacion(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(() => post(`/${uno(d)}/liquidar-habilitacion`), 'Quedó cargado lo que se paga para habilitar.');
}

export async function habilitar(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(async () => {
    if (!texto(d, 'fecha')) throw new DatoInvalido('Escribí la fecha de habilitación.');
    await post(`/${uno(d)}/habilitar`, { fecha: texto(d, 'fecha') });
  }, 'Antena habilitada.');
}

// --- Cuenta -------------------------------------------------------------------------------------

export async function liquidarAnual(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(() => post(`/${uno(d)}/anual`), 'Quedó cargada la inspección anual.');
}

export async function liquidarTodas(): Promise<EstadoAccion> {
  return guardar(() => post('/anual'), 'Quedó cargada la inspección anual de las antenas de la lista.');
}

export async function cargarDeuda(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(async () => {
    if (!texto(d, 'al')) throw new DatoInvalido('Escribí a qué fecha es el importe.');
    await post(`/${uno(d)}/deuda`, {
      anio: entero(d, 'anio', 'El año'),
      importe: plata(d, 'importe', 'El importe'),
      al: texto(d, 'al'),
      aclaracion: texto(d, 'aclaracion'),
    });
  }, 'Deuda cargada.');
}

export async function anularCargo(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(() => post(`/cargos/${uno(d)}/anular`, conMotivo(d)), 'Quedó anulado.');
}

export async function emitirBoleta(cargos: string[]): Promise<EstadoAccion> {
  return crear(() => post('/boletas', { cargos }), '/antenas/boletas');
}

export async function emitirCuota(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return crear(() => post(`/cuotas/${uno(d)}/boleta`), '/antenas/boletas');
}

export async function anularBoleta(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(() => post(`/boletas/${uno(d)}/anular`, conMotivo(d)), 'Boleta anulada.');
}

export interface PedidoPlan {
  cargos: string[];
  modalidad: 'contado' | 'normal';
  cuotas: number;
  primera: string | null;
}

export async function calcularPlan(p: PedidoPlan): Promise<Lectura<PropuestaApi>> {
  return leer(() => post<PropuestaApi>('/planes/calcular', p));
}

export async function crearPlan(p: PedidoPlan, total: string): Promise<EstadoAccion> {
  return crear(() => post('/planes', { ...p, total }), '/antenas/planes');
}

export async function bajaPlan(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return guardar(() => post(`/planes/${uno(d)}/baja`, conMotivo(d)), 'Plan dado de baja.');
}

// --- Configuración ------------------------------------------------------------------------------

/** Guarda lo de una pestaña y deja el resto como está. */
async function configurar(
  cambiar: (c: ConfiguracionAntenasApi) => { ajustes?: Partial<AjustesAntenasApi>; documentos?: unknown; controles?: unknown },
): Promise<EstadoAccion> {
  return guardar(async () => {
    const c = await llamarApi<ConfiguracionAntenasApi>(`${ANTENAS}/configuracion`);
    const n = cambiar(c);
    await post(
      '/configuracion',
      {
        ajustes: { ...c.ajustes, ...n.ajustes },
        documentos: n.documentos ?? c.documentos,
        controles: n.controles ?? c.controles,
      },
      'PUT',
    );
  }, 'Configuración guardada.');
}

const si = (d: FormData, campo: string) => d.get(campo) === 'on';

export async function guardarAccesos(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return configurar((c) => ({
    ajustes: {
      empresa: texto(d, 'empresa'),
      ...(c.elige_oficinas && { oficina: texto(d, 'oficina'), oficinas_consulta: d.getAll('oficinas_consulta').map(String) }),
      empresa_carga: si(d, 'empresa_carga'),
      empresa_carga_existentes: si(d, 'empresa_carga_existentes'),
      empresa_inspecciona: si(d, 'empresa_inspecciona'),
      empresa_emite: si(d, 'empresa_emite'),
      empresa_planes: si(d, 'empresa_planes'),
      empresa_deuda: si(d, 'empresa_deuda'),
      empresa_habilita: si(d, 'empresa_habilita'),
      empresa_anula: si(d, 'empresa_anula'),
    },
  }));
}

export async function guardarCobro(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return configurar(() => ({
    ajustes: {
      vence_dia: entero(d, 'vence_dia', 'El día del vencimiento'),
      vence_mes: entero(d, 'vence_mes', 'El mes del vencimiento'),
      dias_boleta: entero(d, 'dias_boleta', 'Los días para pagar'),
      dias_boleta_vencida: entero(d, 'dias_boleta_vencida', 'Los días para pagar con mora'),
      alta_paga_anual: si(d, 'alta_paga_anual'),
      altura_corte: decimal(d, 'altura_corte', 'La altura') ?? '0',
      torre_azotea: texto(d, 'torre_azotea'),
      azotea_vivienda: texto(d, 'azotea_vivienda'),
    },
  }));
}

export async function guardarPlanes(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return configurar(() => ({
    ajustes: {
      cuotas_maximas: entero(d, 'cuotas_maximas', 'La cantidad de cuotas'),
      dias_primera_cuota: entero(d, 'dias_primera_cuota', 'Los días hasta la primera cuota'),
      sistema_interes: texto(d, 'sistema_interes') === 'directo' ? 'directo' : 'sobre_saldo',
      plan_solo_vencidas: si(d, 'plan_solo_vencidas'),
    },
  }));
}

export async function guardarInspeccion(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  return configurar(() => ({
    ajustes: {
      exige_inspeccion: si(d, 'exige_inspeccion'),
      dias_subsanar: entero(d, 'dias_subsanar', 'Los días para corregir'),
    },
  }));
}

/** Un papel o un punto de control: agrega uno (sin `id`) o cambia el que se eligió. */
export async function guardarRenglon(_a: EstadoAccion | null, d: FormData): Promise<EstadoAccion> {
  const lista = texto(d, 'lista') === 'controles' ? 'controles' : 'documentos';
  const nuevo = { texto: texto(d, 'texto'), activo: si(d, 'activo'), obligatorio: lista === 'controles' || si(d, 'obligatorio') };
  const id = texto(d, 'id');
  return configurar((c) => ({
    [lista]: id ? c[lista].map((r) => (r.id === id ? { id, ...nuevo } : r)) : [...c[lista], nuevo],
  }));
}
