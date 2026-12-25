/**
 * Lo que el inspector hizo y todavía no llegó al servidor.
 *
 * - Cada visita y cada resultado se guardan en el celular ANTES de mandarse. La clave la pone el
 *   celular: si un envío se repite, el servidor no lo duplica.
 * - Nada se descarta por fallar: se reintenta cada vez más espaciado, hasta una vez por hora.
 * - Primero van los datos y después las fotos, así una foto que no sube no frena la visita.
 * - Lo que ya llegó se borra del celular: tiene firmas y documentos.
 */

import type { Almacen } from './almacen';

export type TipoFoto = 'fachada' | 'boleta' | 'firma';
export type Fotos = Partial<Record<TipoFoto, string>>;

export interface Visita {
  clave: string;
  padron_id: string | null;
  fecha: string;
  lat: number | null;
  lon: number | null;
  identidad: { razon_social: string; titular: string; dni_propietario: string; nombre_fantasia: string };
  domicilio: { calle: string; numero: string; cardinal: string; nomenclatura_catastral: string };
  control: { item_id: string; respuesta: 'cumple' | 'no_cumple' | 'no_corresponde'; nota: string }[];
  firma: {
    estado: 'firmada' | 'se_nego' | 'sin_autorizado';
    texto: string;
    version: string;
    nombre: string;
    dni: string;
    motivo: string;
    firmado_en: string | null;
  };
}

export interface Marca {
  resultado: string;
  conforme: boolean | null;
  observaciones: string;
  /** Clave de la visita que se hizo en esa parada; vacía si no hubo. */
  visita: string;
  marcada_en: string;
}

interface Base {
  clave: string;
  /** Qué inspector lo hizo: otro que use el mismo celular no lo puede mandar por él. */
  inspector: string;
  /** Para mostrar. */
  nombre: string;
  /** Cambia cada vez que se reemplaza: lo que se está mandando puede haber quedado viejo. */
  revision: string;
  orden: number;
  intentos: number;
  proximo: number;
  error: string;
}

export type Entrada =
  | (Base & { tipo: 'visita'; cuerpo: Visita; recibida: boolean; fotos: Fotos })
  | (Base & { tipo: 'marca'; parada: string; cuerpo: Marca });

export type Envio = (metodo: 'POST' | 'PUT', ruta: string, cuerpo: unknown) => Promise<unknown>;

/** No hay conexión, o la sesión venció: no es un problema de lo que se manda. */
export class SinConexion extends Error {}
export class SesionVencida extends Error {}

const PRIMERA_ESPERA = 5_000;
const ESPERA_MAXIMA = 60 * 60 * 1000;

export function espera(intentos: number): number {
  return Math.min(PRIMERA_ESPERA * 2 ** Math.max(0, intentos - 1), ESPERA_MAXIMA);
}

export function clavePropia(): string {
  return `visita-${crypto.randomUUID()}`;
}

const nueva = (inspector: string, nombre: string, ahora: number) => ({
  inspector,
  nombre,
  revision: crypto.randomUUID(),
  orden: ahora,
  intentos: 0,
  proximo: 0,
  error: '',
});

export async function encolarVisita(
  almacen: Almacen,
  inspector: string,
  nombre: string,
  cuerpo: Visita,
  fotos: Fotos,
): Promise<void> {
  await almacen.ponerEnCola({
    ...nueva(inspector, nombre, Date.now()),
    tipo: 'visita',
    clave: cuerpo.clave,
    cuerpo,
    recibida: false,
    fotos,
  });
}

/** Volver a marcar la misma parada reemplaza lo que no se mandó, sin perder la visita que tenía. */
export async function encolarMarca(
  almacen: Almacen,
  inspector: string,
  nombre: string,
  parada: string,
  cuerpo: Marca,
): Promise<void> {
  const clave = `parada-${parada}`;
  const previa = (await almacen.cola()).find((e) => e.clave === clave);
  const visita = cuerpo.visita || (previa?.tipo === 'marca' ? previa.cuerpo.visita : '');
  await almacen.ponerEnCola({
    ...nueva(inspector, nombre, Date.now()),
    tipo: 'marca',
    clave,
    parada,
    cuerpo: { ...cuerpo, visita },
  });
}

export async function pendientes(almacen: Almacen, inspector: string): Promise<Entrada[]> {
  return (await almacen.cola()).filter((e) => e.inspector === inspector).sort((a, b) => a.orden - b.orden);
}

/** Para reintentar ya lo que quedó esperando. */
export async function adelantar(almacen: Almacen, inspector: string): Promise<void> {
  for (const e of await pendientes(almacen, inspector)) await almacen.ponerEnCola({ ...e, proximo: 0 });
}

const actual = async (almacen: Almacen, e: Entrada) =>
  (await almacen.cola()).find((x) => x.clave === e.clave && x.revision === e.revision);

async function mandarDatos(almacen: Almacen, e: Entrada, enviar: Envio): Promise<void> {
  if (e.tipo === 'marca') {
    await enviar('PUT', `paradas/${e.parada}`, e.cuerpo);
    // Si mientras tanto el inspector la cambió, la nueva sigue en la cola.
    if (await actual(almacen, e)) await almacen.sacarDeCola(e.clave);
    return;
  }
  await enviar('POST', 'visitas', e.cuerpo);
  await almacen.ponerEnCola({ ...e, recibida: true, intentos: 0, error: '' });
}

async function mandarFotos(almacen: Almacen, e: Entrada, enviar: Envio): Promise<void> {
  if (e.tipo !== 'visita') return;
  const faltan = { ...e.fotos };
  for (const tipo of Object.keys(faltan) as TipoFoto[]) {
    await enviar('PUT', `visitas/${encodeURIComponent(e.clave)}/fotos/${tipo}`, { contenido_base64: faltan[tipo] });
    delete faltan[tipo];
    await almacen.ponerEnCola({ ...e, fotos: { ...faltan } });
  }
  await almacen.sacarDeCola(e.clave);
}

let enCurso: Promise<void> | null = null;

/**
 * Manda lo pendiente, en el orden en que se hizo. Dos llamadas a la vez comparten el mismo envío.
 * Corta con `SinConexion` o `SesionVencida`; cualquier otro error queda anotado en lo que falló.
 */
export function enviarPendientes(almacen: Almacen, inspector: string, enviar: Envio, ahora = Date.now()): Promise<void> {
  enCurso ??= recorrer(almacen, inspector, enviar, ahora).finally(() => (enCurso = null));
  return enCurso;
}

const esFoto = (e: Entrada) => e.tipo === 'visita' && e.recibida;

async function recorrer(almacen: Almacen, inspector: string, enviar: Envio, ahora: number): Promise<void> {
  // Con poca señal pasan los datos de todo antes que la primera foto.
  for (const fotos of [false, true]) {
    for (const { clave } of await pendientes(almacen, inspector)) {
      const cola = await almacen.cola();
      const e = cola.find((x) => x.clave === clave);
      if (!e || e.proximo > ahora || esFoto(e) !== fotos) continue;
      // El resultado de una parada espera a que llegue su visita.
      if (e.tipo === 'marca' && e.cuerpo.visita) {
        const visita = cola.find((x) => x.clave === e.cuerpo.visita);
        if (visita?.tipo === 'visita' && !visita.recibida) continue;
      }
      try {
        await (fotos ? mandarFotos : mandarDatos)(almacen, e, enviar);
      } catch (error) {
        if (error instanceof SinConexion || error instanceof SesionVencida) throw error;
        const quedo = await actual(almacen, e);
        if (!quedo) continue;
        const intentos = quedo.intentos + 1;
        await almacen.ponerEnCola({
          ...quedo,
          intentos,
          proximo: ahora + espera(intentos),
          error: error instanceof Error ? error.message : 'No se pudo mandar.',
        });
      }
    }
  }
}
