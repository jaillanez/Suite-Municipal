'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { EstadoAccion } from '@/lib/presupuesto';
import {
  type BusquedaApi,
  type CalculoApi,
  type ComerciosApi,
  type EstadoCalculo,
  type HistorialApi,
  type PersonasApi,
  type PropietariosApi,
  type RenglonArancel,
  renglonArancel,
  type RevisionInformeApi,
} from '@/lib/rentas';

const API = '/api/v1/rentas';

/** Lo cargado se ve también en Comercio, que comparte el registro. */
function refrescar() {
  revalidatePath('/rentas', 'layout');
  revalidatePath('/comercio', 'layout');
}

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

const opcional = (datos: FormData, campo: string) => texto(datos, campo) || null;
/** «1.250,50» o «1250.5» a «1250.50»; vacío, null. */
const decimal = (datos: FormData, campo: string) => {
  const t = texto(datos, campo);
  if (!t) return null;
  // «1.250» son mil doscientos cincuenta; las coordenadas llevan signo y no entran acá.
  return t.includes(',') || /^\d{1,3}(\.\d{3})+$/.test(t) ? t.replace(/\./g, '').replace(',', '.') : t;
};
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
    refrescar();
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
  return calcular('arancel', datos, { ...renglonArancel(datos) });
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
      aplica_tope: texto(datos, 'aplica_tope') === 'si',
      dias_vencimiento: dias,
      rubros: Object.fromEntries(
        datos.getAll('rubro').map((r) => [String(r), datos.getAll(`oficinas:${String(r)}`).map(String)]),
      ),
      comercio_carga: marcado(datos, 'comercio_carga'),
      comercio_ve_deuda: marcado(datos, 'comercio_ve_deuda'),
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
  renglones: RenglonArancel[];
}): Promise<{ ok: true; id: string } | { ok: false; mensaje: string }> {
  try {
    const r = await llamarApi<{ id: string }>(`${API}/liquidaciones`, { method: 'POST', body: JSON.stringify(datos) });
    refrescar();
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

async function buscar<T>(que: string, texto: string): Promise<{ ok: true; datos: T } | { ok: false; mensaje: string }> {
  try {
    const datos = await llamarApi<T>(`${API}/contribuyentes/${que}`, {
      method: 'POST',
      body: JSON.stringify({ texto: texto.slice(0, 100) }),
    });
    return { ok: true, datos };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos buscar.' };
  }
}

/** Quienes tienen un comercio; con texto, cualquiera del registro. */
export async function buscarPropietarios(texto: string) {
  return buscar<PropietariosApi>('propietarios', texto);
}

export async function buscarComercios(texto: string) {
  return buscar<ComerciosApi>('comercios/buscar', texto);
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

// --- Alta, edición y baja ----------------------------------------------------------------------

const PERSONAS = `${API}/contribuyentes/personas`;

/** La dirección de la API del contribuyente, el inmueble o el comercio que viaja en el formulario. */
function duenio(datos: FormData): string {
  const que = texto(datos, 'que');
  const base = que === 'inmueble' ? 'inmuebles' : que === 'comercio' ? 'comercios' : 'personas';
  return `${API}/contribuyentes/${base}/${ruta(datos, 'cual')}`;
}

/** Lo que devuelve un formulario de alta o edición: a qué ficha ir (sin la sección), o qué corregir. */
export type Guardado =
  | { ok: true; mensaje: string; ir: string }
  /** `repetido`: el DNI o CUIT que ya tenía ficha. */
  | { ok: false; mensaje: string; repetido?: string };

async function guardar(
  url: string,
  metodo: 'POST' | 'PUT',
  cuerpo: unknown,
  mensaje: string,
  ir: (id: string) => string,
): Promise<Guardado> {
  try {
    const r = await llamarApi<{ id: string } | undefined>(url, { method: metodo, body: JSON.stringify(cuerpo) });
    refrescar();
    return { ok: true, mensaje, ir: ir(r?.id ?? '') };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos guardar los datos.' };
  }
}

const PARTES = [
  'calle',
  'numero',
  'cardinal',
  'piso',
  'depto',
  'barrio',
  'manzana',
  'casa',
  'localidad',
  'provincia',
  'codigo_postal',
] as const;

const domicilio = (datos: FormData, cual: string) =>
  Object.fromEntries(PARTES.map((parte) => [parte, texto(datos, `${cual}.${parte}`)]));

const numero = (datos: FormData, campo: string) => (texto(datos, campo) ? Number(texto(datos, campo)) : null);

/** Los campos de texto que se mandan tal como se escribieron. */
const textos = <C extends string>(datos: FormData, ...campos: C[]) =>
  Object.fromEntries(campos.map((campo) => [campo, texto(datos, campo)])) as Record<C, string>;

const datosContribuyente = (datos: FormData) => ({
  ...textos(
    datos,
    'documento',
    'apellido',
    'nombres',
    'razon_social',
    'naturaleza',
    'condicion_iva',
    'categoria_monotributo',
    'ingresos_brutos',
    'celular',
    'telefono',
    'correo',
    'representante',
    'representante_documento',
    'representante_cargo',
    'representante_celular',
    'representante_correo',
    'observaciones',
  ),
  riva: marcado(datos, 'riva'),
  real: domicilio(datos, 'real'),
  fiscal: marcado(datos, 'fiscal_igual') ? null : domicilio(datos, 'fiscal'),
  avisos: marcado(datos, 'avisos_igual') ? null : domicilio(datos, 'avisos'),
});

export async function guardarContribuyente(datos: FormData): Promise<Guardado> {
  const id = texto(datos, 'persona');
  const cuerpo = datosContribuyente(datos);
  const cuitDeEmpresa = /^3\d{10}$/.test(cuerpo.documento.replace(/\D/g, ''));
  if (texto(datos, 'clase') === 'empresa' && !cuitDeEmpresa) {
    return { ok: false, mensaje: 'Una empresa se carga con su CUIT, que empieza con 3.' };
  }
  if (texto(datos, 'clase') === 'persona' && cuitDeEmpresa) {
    return { ok: false, mensaje: 'Ese CUIT es de una empresa: elegí «Empresa o institución».' };
  }
  if (id) {
    return guardar(
      `${PERSONAS}/${encodeURIComponent(id)}/registro`,
      'PUT',
      { ...cuerpo, version: Number(texto(datos, 'version')) },
      'Se guardaron los datos.',
      () => `personas/${id}?ver=datos`,
    );
  }
  try {
    const nuevo = await llamarApi<{ id: string }>(PERSONAS, { method: 'POST', body: JSON.stringify(cuerpo) });
    refrescar();
    return { ok: true, mensaje: 'Se cargó el contribuyente.', ir: `personas/${nuevo.id}` };
  } catch (e) {
    if (!(e instanceof ErrorApi)) return { ok: false, mensaje: 'No pudimos guardar el contribuyente.' };
    return { ok: false, mensaje: e.message, repetido: e.estado === 409 ? cuerpo.documento : undefined };
  }
}

const ubicacion = (datos: FormData) => ({
  latitud: decimal(datos, 'latitud'),
  longitud: decimal(datos, 'longitud'),
});

const datosInmueble = (datos: FormData) => ({
  ...textos(datos, 'distrito', 'tipo', 'categoria', 'subdivision', 'consorcio', 'observaciones'),
  partes: domicilio(datos, 'partes'),
  propiedad_horizontal: marcado(datos, 'propiedad_horizontal'),
  unidades_excedentes: numero(datos, 'unidades_excedentes') ?? 0,
  unidades_resultantes: numero(datos, 'unidades_resultantes'),
  cloaca: { si: true, no: false }[texto(datos, 'cloaca')] ?? null,
  superficie: decimal(datos, 'superficie'),
  superficie_cubierta: decimal(datos, 'superficie_cubierta'),
  vivienda_unica: marcado(datos, 'vivienda_unica'),
  ...ubicacion(datos),
});

/** Con `persona` es uno nuevo, a su nombre; si no, se modifica el de esa nomenclatura. */
export async function guardarInmueble(datos: FormData): Promise<Guardado> {
  const persona = texto(datos, 'persona');
  const nomenclatura = texto(datos, 'nomenclatura');
  if (persona) {
    return guardar(
      `${PERSONAS}/${encodeURIComponent(persona)}/inmuebles`,
      'POST',
      { nomenclatura, ...datosInmueble(datos) },
      'Se cargó el inmueble.',
      () => `personas/${persona}?ver=inmuebles`,
    );
  }
  return guardar(
    `${API}/contribuyentes/inmuebles/${encodeURIComponent(nomenclatura)}/registro`,
    'PUT',
    { ...datosInmueble(datos), version: Number(texto(datos, 'version')) },
    'Se guardaron los datos.',
    () => `${nomenclatura}?ver=datos`,
  );
}

export async function vincularInmueble(_: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const nomenclatura = texto(datos, 'nomenclatura').replace(/[\s.\-/]/g, '');
  if (!/^(\d{12}|\d{15})$/.test(nomenclatura)) {
    return { ok: false, mensaje: 'La nomenclatura catastral lleva 12 o 15 números.' };
  }
  datos.set('nomenclatura', nomenclatura);
  return confirmarInmueble(null, datos);
}

/** Un renglón por cartel; los que quedaron vacíos no se mandan. */
function anuncios(datos: FormData) {
  const cantidades = datos.getAll('anuncio_cantidad').map(String);
  const metros = datos.getAll('anuncio_m2').map((v) => {
    const uno = new FormData();
    uno.set('m2', String(v));
    return decimal(uno, 'm2');
  });
  return datos
    .getAll('anuncio_tipo')
    .map((tipo, n) => ({ tipo: String(tipo), m2: metros[n], cantidad: Number(cantidades[n]) || 1 }))
    .filter((a) => a.tipo || a.m2);
}

const datosComercio = (datos: FormData) => ({
  solicitud_id: opcional(datos, 'solicitud'),
  ...textos(
    datos,
    'nombre',
    'rubro',
    'nomenclatura',
    'numero',
    'modalidad',
    'regimen',
    'zona',
    'tenencia',
    'galeria',
    'celular',
    'correo',
    'observaciones',
  ),
  partes: domicilio(datos, 'partes'),
  inicio_el: opcional(datos, 'inicio_el'),
  inscripto_el: opcional(datos, 'inscripto_el'),
  superficie: decimal(datos, 'superficie'),
  ingresos: decimal(datos, 'ingresos'),
  ingresos_mes: opcional(datos, 'ingresos_mes'),
  declarado_el: opcional(datos, 'declarado_el'),
  estacional: marcado(datos, 'estacional'),
  alumnos: numero(datos, 'alumnos'),
  libreta_vence_el: opcional(datos, 'libreta_vence_el'),
  manipulacion_vence_el: opcional(datos, 'manipulacion_vence_el'),
  concesion_hasta: opcional(datos, 'concesion_hasta'),
  mesas_m2: decimal(datos, 'mesas_m2'),
  boxes: numero(datos, 'boxes') ?? 0,
  anuncios: anuncios(datos),
  ...ubicacion(datos),
});

/** Con `persona` es uno nuevo, a su nombre; si no, se modifica el que viaja en `comercio`. */
export async function guardarComercio(datos: FormData): Promise<Guardado> {
  const persona = texto(datos, 'persona');
  if (persona) {
    return guardar(
      `${PERSONAS}/${encodeURIComponent(persona)}/comercios`,
      'POST',
      datosComercio(datos),
      'Se cargó el comercio.',
      (id) => `comercios/${id}`,
    );
  }
  const id = texto(datos, 'comercio');
  return guardar(
    `${API}/contribuyentes/comercios/${encodeURIComponent(id)}/registro`,
    'PUT',
    { ...datosComercio(datos), version: Number(texto(datos, 'version')) },
    'Se guardaron los datos.',
    () => `comercios/${id}`,
  );
}

export async function darDeBaja(_: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${duenio(datos)}/baja`,
    'POST',
    { desde: texto(datos, 'desde'), motivo: texto(datos, 'observacion') },
    'Quedó dado de baja.',
    'No pudimos darlo de baja.',
  );
}

export async function reactivar(_: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(`${duenio(datos)}/baja`, 'DELETE', undefined, 'Está activo de nuevo.', 'No pudimos reactivarlo.');
}

/** Sube los archivos de a uno: si uno no sirve, los demás quedan igual. */
export async function subirDocumentos(_: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const archivos = datos.getAll('archivos').filter((a): a is File => a instanceof File && a.size > 0);
  if (archivos.length === 0) return { ok: false, mensaje: 'Elegí al menos un archivo o sacá una foto.' };
  const errores: string[] = [];
  for (const archivo of archivos) {
    const cuerpo = {
      descripcion: texto(datos, 'descripcion'),
      nombre: archivo.name,
      contenido: Buffer.from(await archivo.arrayBuffer()).toString('base64'),
    };
    const r = await ejecutar(`${duenio(datos)}/documentos`, 'POST', cuerpo, '', `${archivo.name}: no pudimos subirlo.`);
    if (!r.ok) errores.push(r.mensaje);
  }
  const subidos = archivos.length - errores.length;
  if (subidos === 0) return { ok: false, mensaje: errores.join(' ') };
  const cuantos = subidos === 1 ? 'Se subió 1 archivo.' : `Se subieron ${subidos} archivos.`;
  return { ok: true, mensaje: errores.length ? `${cuantos} No se subió: ${errores.join(' ')}` : cuantos };
}

export async function quitarDocumento(_: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/contribuyentes/documentos/${ruta(datos, 'documento')}`,
    'DELETE',
    undefined,
    'Se quitó el documento.',
    'No pudimos quitar el documento.',
  );
}
