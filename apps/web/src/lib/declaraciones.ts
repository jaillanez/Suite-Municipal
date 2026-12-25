/** Declaración jurada de los comercios: tipos de la API y armado de lo que se envía. */
import { aDecimal } from './presupuesto';

export interface EjercicioDdjjApi {
  anio: number;
  vence_el: string;
  abierta: boolean;
  iva_obligatoria: boolean;
  sin_iva: boolean;
}

export interface OpcionApi {
  valor: string;
  etiqueta: string;
}

export interface ListasDdjjApi {
  actividades: OpcionApi[];
  caracteres: OpcionApi[];
  papeles: OpcionApi[];
}

export interface ResumenDdjjApi {
  id: string;
  ejercicio: number;
  numero: string;
  estado: string;
  estado_etiqueta: string;
  comercio: string;
  nombre: string;
  cuit: string;
  presentada_el: string | null;
  fuera_de_termino: boolean;
}

export interface DatosDdjjApi {
  cuit: string;
  nombre: string;
  comercio: string;
  domicilio: string;
  numero_comercio: string;
  actividad: string;
  situacion: string;
  importe: string;
  ventas: string | null;
  compras: string | null;
  alumnos: number | null;
  aclaracion: string;
  firmante: string;
  dni: string;
  caracter: string;
  correo: string;
  telefono: string;
}

export interface PapelDdjjApi {
  id: string;
  papel: string;
  etiqueta: string;
  nombre: string;
  tamano: number;
  subido_en: string;
}

export interface DeclaracionApi {
  resumen: ResumenDdjjApi;
  datos: DatosDdjjApi;
  actividad: string;
  caracter: string;
  declarado: { etiqueta: string; valor: string }[];
  control: string;
  motivo: string;
  rectifica: string;
  papeles: PapelDdjjApi[];
}

export interface MiDeclaracionApi {
  declaracion: DeclaracionApi;
  ejercicio: EjercicioDdjjApi;
  se_corrige: boolean;
  se_rectifica: boolean;
  faltan: string[];
  pide_poder: boolean;
}

export interface CuentaApi {
  nombre: string;
  correo: string;
  ejercicios: EjercicioDdjjApi[];
  declaraciones: ResumenDdjjApi[];
  solicitudes: {
    id: string;
    numero: string;
    nombre: string;
    estado: string;
    estado_etiqueta: string;
    presentada_en: string;
  }[];
}

export interface InicioDdjjApi {
  ejercicios: EjercicioDdjjApi[];
  listas: ListasDdjjApi;
  archivo_max_mb: number;
}

export interface BandejaDdjjApi {
  filas: (ResumenDdjjApi & { origen: string; arca_resultado: string })[];
  cantidades: Record<string, number>;
  hay_mas: boolean;
}

export interface FichaDdjjApi {
  declaracion: DeclaracionApi;
  origen: string;
  arca_resultado: string;
  arca_detalle: string;
  arca_por: string;
  arca_en: string | null;
  zona: string;
  categoria: string;
  calculo: { total?: string | null } | null;
  comercio_id: string | null;
  tasas: { zona: string; categoria: string; total: string | null; pasos: string[]; avisos: string[] }[];
  comercios: { id: string; nombre: string; domicilio: string; zona: string }[];
  otras: ResumenDdjjApi[];
  historial: { en: string; por: string; que: string; detalle: string }[];
}

/** La oficina no ve los borradores. */
export const ESTADOS_BANDEJA = [
  { valor: 'PRESENTADA', etiqueta: 'Presentadas' },
  { valor: 'OBSERVADA', etiqueta: 'Para corregir' },
  { valor: 'ACEPTADA', etiqueta: 'Aceptadas' },
  { valor: 'RECHAZADA', etiqueta: 'Rechazadas' },
  { valor: 'REEMPLAZADA', etiqueta: 'Reemplazadas' },
];

export function claseEstadoDdjj(estado: string): string {
  if (estado === 'ACEPTADA') return 'bg-green-50 text-exito border-exito/30';
  if (estado === 'RECHAZADA') return 'bg-red-50 text-error border-error/30';
  if (estado === 'OBSERVADA' || estado === 'BORRADOR') return 'bg-amber-50 text-amber-900 border-amber-300';
  if (estado === 'REEMPLAZADA') return 'bg-fondo text-suave border-borde';
  return 'bg-marca-50 text-marca-700 border-marca-100';
}

/** 30500000003 → 30-50000000-3 */
export function cuitConGuiones(cuit: string): string {
  return cuit.length === 11 ? `${cuit.slice(0, 2)}-${cuit.slice(2, 10)}-${cuit.slice(10)}` : cuit;
}

export class DatoInvalido extends Error {}

const TEXTOS = [
  'cuit',
  'nombre',
  'comercio',
  'domicilio',
  'numero_comercio',
  'actividad',
  'situacion',
  'aclaracion',
  'firmante',
  'dni',
  'caracter',
  'correo',
  'telefono',
] as const;

/** Lo escrito en el formulario, como lo espera la API. Un importe mal escrito no se manda como vacío. */
export function cuerpoDeclaracion(datos: FormData): Record<string, unknown> {
  const cuerpo: Record<string, unknown> = {};
  for (const campo of TEXTOS) cuerpo[campo] = String(datos.get(campo) ?? '').trim();
  for (const campo of ['importe', 'ventas', 'compras']) {
    const texto = String(datos.get(campo) ?? '').trim();
    if (!texto) continue;
    const valor = aDecimal(texto);
    if (valor === null) throw new DatoInvalido('Revisá el importe: escribilo como 12.500.000,00.');
    cuerpo[campo] = valor;
  }
  const alumnos = String(datos.get('alumnos') ?? '').trim();
  if (alumnos) {
    if (!/^\d{1,6}$/.test(alumnos)) throw new DatoInvalido('La cantidad de alumnos va en números, por ejemplo 120.');
    cuerpo.alumnos = Number(alumnos);
  }
  return cuerpo;
}

export async function papelParaEnviar(papel: string, archivo: File) {
  return {
    papel,
    nombre: archivo.name,
    contenido_base64: Buffer.from(await archivo.arrayBuffer()).toString('base64'),
  };
}
