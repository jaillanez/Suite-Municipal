'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { EstadoAccion } from '@/lib/presupuesto';
import type { BusquedaApi, CalculoApi, EstadoCalculo, HistorialApi, PersonasApi, RevisionInformeApi } from '@/lib/rentas';

const API = '/api/v1/rentas';

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

const marcado = (datos: FormData, campo: string) => datos.get(campo) === 'on';
const ruta = (datos: FormData, campo: string) => encodeURIComponent(texto(datos, campo));

async function ejecutar(
  url: string,
  metodo: string,
  cuerpo: unknown,
  exito: string,
  generico: string,
): Promise<EstadoAccion> {
  try {
    await llamarApi(url, { method: metodo, body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) });
    revalidatePath('/rentas', 'layout');
    return { ok: true, mensaje: exito };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : generico };
  }
}

// --- Calculadora (no guarda nada) --------------------------------------------------------------

async function calcular(que: string, datos: FormData, cuerpo: Record<string, unknown>): Promise<EstadoCalculo> {
  const fecha = texto(datos, 'fecha');
  if (!fecha) return { ok: false, mensaje: 'Escribí la fecha del cálculo.' };
  try {
    const calculo = await llamarApi<CalculoApi>(`${API}/calcular/${que}`, {
      method: 'POST',
      body: JSON.stringify({ fecha, ...cuerpo }),
    });
    return { ok: true, calculo };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos hacer el cálculo.' };
  }
}

const bonificaciones = (datos: FormData) => ({
  responsable: marcado(datos, 'responsable'),
  riva: marcado(datos, 'riva'),
  electronico: marcado(datos, 'electronico'),
});

/** Un entero escrito a mano, vacío como null; undefined si no se entiende. */
function entero(valor: string): number | null | undefined {
  if (!valor) return null;
  const limpio = valor.replace(/\./g, '');
  return /^\d{1,7}$/.test(limpio) ? Number(limpio) : undefined;
}

export async function calcularInmueble(_a: EstadoCalculo | null, datos: FormData): Promise<EstadoCalculo> {
  const excedentes = entero(texto(datos, 'unidades_excedentes'));
  if (excedentes === undefined) return { ok: false, mensaje: 'Las unidades excedentes van en números enteros.' };
  return calcular('inmueble', datos, {
    categoria: texto(datos, 'categoria'),
    propiedad_horizontal: marcado(datos, 'propiedad_horizontal'),
    baldio: marcado(datos, 'baldio'),
    unidades_excedentes: excedentes ?? 0,
    pago: texto(datos, 'pago') || 'mensual',
    bonificaciones: bonificaciones(datos),
  });
}

export async function calcularComercio(_a: EstadoCalculo | null, datos: FormData): Promise<EstadoCalculo> {
  const alumnos = entero(texto(datos, 'alumnos'));
  if (alumnos === undefined) return { ok: false, mensaje: 'La cantidad de alumnos va en números enteros.' };
  return calcular('comercio', datos, {
    regimen: texto(datos, 'regimen'),
    categoria: texto(datos, 'categoria'),
    zona: texto(datos, 'zona'),
    facturacion: texto(datos, 'facturacion'),
    alumnos,
    alta_nueva: marcado(datos, 'alta_nueva'),
    pago: texto(datos, 'pago') || 'mensual',
    bonificaciones: bonificaciones(datos),
  });
}

export async function calcularArancel(_a: EstadoCalculo | null, datos: FormData): Promise<EstadoCalculo> {
  const codigo = texto(datos, 'codigo');
  if (!codigo) return { ok: false, mensaje: 'Elegí el arancel.' };
  return calcular('arancel', datos, { codigo, cantidades: datos.getAll('cantidad').map((c) => String(c).trim()) });
}

// --- Normas y valores --------------------------------------------------------------------------

export async function guardarNorma(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const id = ruta(datos, 'id');
  const vigente = texto(datos, 'vigente_desde');
  if (!vigente) return { ok: false, mensaje: 'Escribí desde cuándo rige.' };
  const cuerpo = {
    nombre: texto(datos, 'nombre'),
    numero: texto(datos, 'numero'),
    fecha_sancion: texto(datos, 'fecha_sancion') || null,
    vigente_desde: vigente,
    confirmada: marcado(datos, 'confirmada'),
  };
  if (id) {
    return ejecutar(`${API}/normas/${id}`, 'PUT', cuerpo, 'Se guardó la norma.', 'No pudimos guardar la norma.');
  }
  return ejecutar(
    `${API}/normas`,
    'POST',
    { ...cuerpo, copiar_de: texto(datos, 'copiar_de') || null },
    'Se agregó la norma. Entrá en «Ver valores» para cargar lo que cambia.',
    'No pudimos agregar la norma.',
  );
}

export async function borrarNorma(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/normas/${ruta(datos, 'id')}`,
    'DELETE',
    undefined,
    'Se borró la norma con sus valores.',
    'No pudimos borrar la norma.',
  );
}

export async function guardarValor(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/normas/${ruta(datos, 'norma')}/valores/${ruta(datos, 'codigo')}`,
    'PUT',
    { valor: texto(datos, 'valor'), articulo: texto(datos, 'articulo') },
    'Se guardó el valor.',
    'No pudimos guardar el valor.',
  );
}

export async function quitarValor(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/normas/${ruta(datos, 'norma')}/valores/${ruta(datos, 'codigo')}`,
    'DELETE',
    undefined,
    'Se quitó el valor de esta norma.',
    'No pudimos quitar el valor.',
  );
}

export async function guardarConfiguracion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const dias = entero(texto(datos, 'dias_vencimiento'));
  if (dias === null || dias === undefined) return { ok: false, mensaje: 'Escribí los días para pagar, por ejemplo 30.' };
  return ejecutar(
    `${API}/configuracion`,
    'PUT',
    {
      oficina_rentas: texto(datos, 'oficina_rentas'),
      oficinas_consulta: datos.getAll('oficinas_consulta').map(String),
      redondeo: texto(datos, 'redondeo'),
      orden_baldio: texto(datos, 'orden_baldio'),
      dias_vencimiento: dias,
      rubros: Object.fromEntries(
        datos.getAll('rubro').map((r) => [String(r), datos.getAll(`oficinas:${String(r)}`).map(String)]),
      ),
    },
    'Se guardó la configuración.',
    'No pudimos guardar la configuración.',
  );
}

// --- Liquidaciones de aranceles ----------------------------------------------------------------

export async function buscarHistorial(
  documento: string,
): Promise<{ ok: true; historial: HistorialApi } | { ok: false; mensaje: string }> {
  try {
    const historial = await llamarApi<HistorialApi>(`${API}/personas/historial`, {
      method: 'POST',
      body: JSON.stringify({ documento }),
    });
    return { ok: true, historial };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos buscar lo que ya pagó.' };
  }
}

export async function emitirLiquidacion(datos: {
  contribuyente: string;
  documento: string;
  objeto: string;
  objeto_numero: string;
  referencia: string;
  renglones: { codigo: string; cantidades: string[] }[];
}): Promise<{ ok: true; id: string } | { ok: false; mensaje: string }> {
  try {
    const r = await llamarApi<{ id: string }>(`${API}/liquidaciones`, { method: 'POST', body: JSON.stringify(datos) });
    revalidatePath('/rentas', 'layout');
    return { ok: true, id: r.id };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos emitir la liquidación.' };
  }
}

export async function anularLiquidacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/liquidaciones/${ruta(datos, 'id')}/anular`,
    'POST',
    { motivo: texto(datos, 'observacion') },
    'Se anuló la liquidación.',
    'No pudimos anular la liquidación.',
  );
}

// --- Contribuyentes: informes del sistema actual -----------------------------------------------

export async function buscarContribuyentes(
  texto: string,
  solo_con_cuenta = false,
): Promise<{ ok: true; resultado: BusquedaApi; personas: PersonasApi } | { ok: false; mensaje: string }> {
  const buscado = texto.slice(0, 100);
  try {
    const [resultado, personas] = await Promise.all([
      llamarApi<BusquedaApi>(`${API}/contribuyentes/buscar`, {
        method: 'POST',
        body: JSON.stringify({ texto: buscado, solo_con_cuenta }),
      }),
      solo_con_cuenta
        ? { filas: [], hay_mas: false }
        : llamarApi<PersonasApi>(`${API}/contribuyentes/personas/buscar`, {
            method: 'POST',
            body: JSON.stringify({ texto: buscado }),
          }),
    ]);
    return { ok: true, resultado, personas };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos buscar.' };
  }
}

/** El Excel en base64, o el mensaje de por qué no sirve. */
async function excel(datos: FormData): Promise<{ archivo: string } | { mensaje: string }> {
  const archivo = datos.get('archivo');
  if (!(archivo instanceof File) || archivo.size === 0) return { mensaje: 'Elegí el archivo de Excel.' };
  if (archivo.size > 5_000_000) return { mensaje: 'El archivo es demasiado grande (hasta 5 MB).' };
  return { archivo: Buffer.from(await archivo.arrayBuffer()).toString('base64') };
}

export async function revisarInforme(
  datos: FormData,
): Promise<{ ok: true; revision: RevisionInformeApi } | { ok: false; mensaje: string }> {
  const x = await excel(datos);
  if ('mensaje' in x) return { ok: false, mensaje: x.mensaje };
  try {
    const revision = await llamarApi<RevisionInformeApi>(`${API}/informes/revisar`, {
      method: 'POST',
      body: JSON.stringify(x),
    });
    return { ok: true, revision };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos leer el archivo.' };
  }
}

export async function subirInforme(datos: FormData): Promise<EstadoAccion> {
  const x = await excel(datos);
  if ('mensaje' in x) return { ok: false, mensaje: x.mensaje };
  const fecha = texto(datos, 'fecha');
  if (!fecha) return { ok: false, mensaje: 'Escribí de qué fecha es el informe.' };
  return ejecutar(`${API}/informes`, 'POST', { ...x, fecha }, 'Se subió el informe.', 'No pudimos subir el informe.');
}

export async function borrarInforme(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/informes/${ruta(datos, 'id')}`,
    'DELETE',
    undefined,
    'Se borró el informe con todos sus datos.',
    'No pudimos borrar el informe.',
  );
}

// --- Ficha de una persona o empresa ------------------------------------------------------------

/** El DNI o CUIT no va en la dirección: se cambia por el identificador de la ficha. */
export async function abrirFicha(documento: string): Promise<{ ok: true; id: string } | { ok: false; mensaje: string }> {
  try {
    const { id } = await llamarApi<{ id: string }>(`${API}/contribuyentes/personas/abrir`, {
      method: 'POST',
      body: JSON.stringify({ documento: documento.slice(0, 20) }),
    });
    return { ok: true, id };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos abrir la ficha.' };
  }
}

const inmuebleDe = (datos: FormData) =>
  `${API}/contribuyentes/personas/${ruta(datos, 'persona')}/inmuebles/${ruta(datos, 'nomenclatura')}`;

export async function confirmarInmueble(_: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(inmuebleDe(datos), 'PUT', undefined, 'El inmueble quedó en su ficha.', 'No pudimos confirmarlo.');
}

export async function quitarInmueble(_: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(inmuebleDe(datos), 'DELETE', undefined, 'Ya no figura como titular.', 'No pudimos quitarlo.');
}

export async function cargarTitular(_: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/contribuyentes/inmuebles/${ruta(datos, 'nomenclatura')}/titular`,
    'POST',
    { documento: texto(datos, 'documento').slice(0, 20) },
    'Se cargó el titular.',
    'No pudimos cargar el titular.',
  );
}
