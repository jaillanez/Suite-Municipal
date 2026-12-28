import { fechaCalendario } from "./fechas";
import { pesos } from "./presupuesto";

/** Tipos de la API de Bancos (libro banco y conciliación) y de Caja, y funciones puras (se prueban
 *  sin servidor). */

export interface OpcionTipoApi {
  valor: string;
  etiqueta: string;
  sentido: "ingreso" | "egreso";
}

export interface AccesoBancosApi {
  ve: boolean;
  opera: boolean;
  administra: boolean;
  /** Vincula cuentas contables: Tesorería, Contaduría o un administrador. */
  vincula: boolean;
  tolerancia_dias: number;
  /** Diferencia máxima de una pareja casi igual (por ejemplo "1.00"). */
  tolerancia_importe: string;
  tipos_manuales: OpcionTipoApi[];
  tipos_desde_renglon: Record<"ingreso" | "egreso", OpcionTipoApi[]>;
}

export interface PeriodoAbiertoApi {
  id: string;
  desde: string;
  hasta: string;
}

export interface CuentaBancoApi {
  id: string;
  banco: string;
  numero: string;
  denominacion: string;
  activa: boolean;
  libro_abierto: boolean;
  fecha_inicio: string | null;
  saldo_inicial: string | null;
  saldo: string | null;
  cheques_sin_debitar: number;
  importe_cheques_sin_debitar: string;
  /** Períodos en curso, del más viejo al más nuevo. */
  conciliaciones_abiertas: PeriodoAbiertoApi[];
  conciliada_hasta: string | null;
}

export interface MovimientoApi {
  id: string;
  fecha: string;
  tipo: string;
  tipo_etiqueta: string;
  sentido: "ingreso" | "egreso";
  importe: string;
  importe_con_signo: string;
  concepto: string;
  comprobante: string;
  origen: "manual" | "pago" | "caja" | "extracto" | "transferencia" | "importado" | "colector";
  anulado: boolean;
  motivo_anulacion: string;
  conciliado: boolean;
  saldo: string | null;
  creado_por: string;
  anulable: boolean;
  /** Recaudación por canal y sus comisiones. */
  canal_id: string | null;
  /** Bruto de la liquidación (recaudación de un canal que acredita el neto). */
  bruto: string | null;
}

export interface LibroApi {
  cuenta_id: string;
  cuenta: string;
  denominacion: string;
  activa: boolean;
  libro_abierto: boolean;
  fecha_inicio: string | null;
  saldo_inicial: string | null;
  desde: string;
  hasta: string;
  saldo_anterior: string | null;
  saldo_final: string | null;
  ingresos: string;
  egresos: string;
  movimientos: MovimientoApi[];
}

export interface ExtractoBreveApi {
  id: string;
  cuenta_id: string;
  cuenta: string;
  desde: string;
  hasta: string;
  saldo_inicial: string;
  saldo_final: string;
  cerrado: boolean;
  renglones: number;
  sueltos: number;
  cerrado_por: string | null;
}

/** Una cuenta con sus conciliaciones, las que están en curso aparte de las cerradas. */
export interface CuentaConciliaciones {
  id: string;
  nombre: string;
  denominacion: string;
  abiertas: ExtractoBreveApi[];
  cerradas: ExtractoBreveApi[];
}

export interface BancoConciliaciones {
  clave: string;
  banco: string;
  /** Conciliaciones en curso de todas sus cuentas. */
  enCurso: number;
  cuentas: CuentaConciliaciones[];
}

/** El mismo banco aunque esté escrito con otras mayúsculas, tildes o espacios. */
const claveBanco = (banco: string) =>
  banco
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");

/** Las conciliaciones por banco y, dentro de cada uno, por cuenta. Entran también las cuentas
 * activas con el libro abierto que todavía no tienen ninguna. Respeta el orden de la lista. */
export function porBanco(
  cuentas: CuentaBancoApi[],
  lista: ExtractoBreveApi[],
): BancoConciliaciones[] {
  const bancos = new Map<string, BancoConciliaciones>();
  const agregar = (banco: string, c: CuentaConciliaciones) => {
    const clave = claveBanco(banco);
    const b = bancos.get(clave) ?? { clave, banco, enCurso: 0, cuentas: [] };
    b.cuentas.push(c);
    b.enCurso += c.abiertas.length;
    bancos.set(clave, b);
  };
  const deCuenta = (id: string) => {
    const suyas = lista.filter((e) => e.cuenta_id === id);
    return {
      abiertas: suyas.filter((e) => !e.cerrado),
      cerradas: suyas.filter((e) => e.cerrado),
    };
  };
  for (const c of cuentas) {
    const suyas = deCuenta(c.id);
    if (suyas.abiertas.length + suyas.cerradas.length > 0 || (c.activa && c.libro_abierto)) {
      agregar(c.banco, {
        id: c.id,
        nombre: `${c.banco} n.º ${c.numero}`,
        denominacion: c.denominacion,
        ...suyas,
      });
    }
  }
  return [...bancos.values()].sort((a, b) => a.banco.localeCompare(b.banco, "es"));
}

/** El banco pedido (por su clave o por una de sus cuentas); si no, el primero con algo en curso. */
export function bancoElegido(
  bancos: BancoConciliaciones[],
  pedido: { banco: string; cuenta: string },
): BancoConciliaciones | undefined {
  return (
    bancos.find((b) => b.clave === pedido.banco) ??
    bancos.find((b) => b.cuentas.some((c) => c.id === pedido.cuenta)) ??
    bancos.find((b) => b.enCurso > 0) ??
    bancos[0]
  );
}

/** Período de una conciliación: «enero de 2026» si es un mes entero; si no, las dos fechas. */
export function nombrePeriodo(desde: string, hasta: string): string {
  if (mesCompleto(desde, hasta)) {
    return new Intl.DateTimeFormat("es-AR", {
      month: "long",
      year: "numeric",
      timeZone: "UTC",
    }).format(new Date(`${desde}T00:00:00Z`));
  }
  return `${fechaCalendario(desde)} al ${fechaCalendario(hasta)}`;
}

/** Lo que conviene saber de la cuenta al empezar una conciliación: qué tiene conciliado y en curso. */
export function situacionConciliacion(c: CuentaBancoApi): string {
  if (!c.libro_abierto) return "falta cargar el saldo inicial de su libro";
  const partes = [];
  if (c.conciliada_hasta) partes.push(`conciliada hasta el ${fechaCalendario(c.conciliada_hasta)}`);
  if (c.conciliaciones_abiertas.length > 0) {
    partes.push(`en curso: ${c.conciliaciones_abiertas.map((p) => nombrePeriodo(p.desde, p.hasta)).join(", ")}`);
  }
  return partes.join("; ");
}

/** La comisión que el banco debitó aparte y de qué depósito es. Solo informa: no concilia. */
export interface ComisionLoteApi {
  /** Sin IVA. */
  importe: string;
  iva: string;
  /** Cuántos depósitos junta; 0 si no se reconoce de cuál es. */
  lotes: number;
  total_lotes: string;
  tasa: string | null;
  esperada: string | null;
  coincide: boolean;
}

export interface RenglonApi {
  id: string;
  fecha: string;
  concepto: string;
  comprobante: string;
  importe: string;
  /** La conciliación del renglón (null si está suelto). Un grupo puede tener varios movimientos
   * del libro, o varios renglones del banco (cada uno muestra el mismo movimiento). */
  grupo_id: string | null;
  automatico: boolean;
  conciliado_por: string | null;
  movimientos: MovimientoApi[];
  renglones_del_grupo: number;
  candidatos: MovimientoApi[];
  tipo_sugerido: string | null;
  transferencia_propia: boolean;
  /** Canal de recaudación que se reconoce en el concepto del banco. */
  canal_id: string | null;
  canal: string | null;
  /** Si el grupo es un canal conciliado por el total del mes: su nombre y la diferencia
   * libro − banco (los movimientos del libro no se repiten en cada renglón). */
  canal_del_grupo: string;
  diferencia_del_grupo: string | null;
  /** Esa diferencia es la comisión que descontó la empresa. */
  es_comision: boolean;
  /** Es una parte de un cobro armado con varios depósitos (puede cruzar de un mes a otro). */
  en_un_cobro: boolean;
  /** Pistas (solo si está suelto): el movimiento del libro de importe casi igual y lo del
   * canal ese día en el banco y en el libro. */
  parecido: MovimientoApi | null;
  /** Banco − libro. */
  diferencia_parecido: string | null;
  dia: DiaCanalApi | null;
  /** La comisión que el banco debitó por ese depósito. */
  comision: ComisionLoteApi | null;
  /** El primer renglón de ese canal y día (lleva el botón «Conciliar el día»). */
  primero_del_dia: boolean;
}

/** Un depósito del banco dentro de un cobro armado. Sin período: es anterior al comienzo del libro. */
export interface ParteCobroApi {
  id: string;
  fecha: string;
  comprobante: string;
  importe: string;
  desde: string | null;
  hasta: string | null;
}

/** Un cobro del libro con los depósitos que lo forman, para conciliar con un botón. */
export interface PropuestaCobroApi {
  cobro: MovimientoApi;
  canal: string;
  partes: ParteCobroApi[];
  /** Libro − banco: solo centavos. */
  diferencia: string;
}

/** Lo que se puede conciliar con la planilla de Excel que armó Tesorería. */
export interface PlanillaConciliacionApi {
  propuestos: (PropuestaCobroApi & {
    /** La diferencia es la comisión que descontó la empresa. */
    es_comision: boolean;
    /** Importes de la planilla que en el banco difieren en centavos. */
    corregidos: { fecha: string; planilla: string; banco: string }[];
  })[];
  ya_conciliados: number;
  avisos: string[];
}

/** Lo conciliado que no se ve como un renglón contra un movimiento. */
export interface ApartadoApi {
  grupo_id: string;
  especie: "anulacion" | "cobro" | "repetido";
  canal: string;
  movimientos: MovimientoApi[];
  partes: ParteCobroApi[];
  nota: string;
  automatico: boolean;
  conciliado_por: string;
  deshacible: boolean;
  revisado: boolean;
}

export interface ArmadosApi {
  propuestas: PropuestaCobroApi[];
  apartados: ApartadoApi[];
  /** Movimientos sueltos con otro igual en el libro. `canal`: es un cobro de una empresa. */
  repetidos: { movimiento_id: string; otro: MovimientoApi; canal: boolean }[];
  /** Falta el extracto anterior al comienzo del libro para armar los primeros cobros. */
  pide_anterior: boolean;
  depositos_anteriores: number;
  /** Libro − banco que ya había al empezar el libro, sin los depósitos anteriores ya conciliados. */
  antes_del_libro: string | null;
  opera: boolean;
}

/** Renglones del banco que van con movimientos del libro. */
export interface GrupoSugeridoApi {
  renglones: { id: string; fecha: string; concepto: string; comprobante: string; importe: string }[];
  movimientos: MovimientoApi[];
  /** Banco − libro. */
  diferencia: string;
  mismo_nombre: boolean;
}

/** «Dame sugerencias»: qué falta para cerrar una conciliación. */
export interface SugerenciasApi {
  cuenta: string;
  desde: string;
  hasta: string;
  cerrado: boolean;
  opera: boolean;
  /** Ya se puede cerrar. */
  listo: boolean;
  sueltos: number;
  neto_sueltos: string;
  diferencia: string;
  extracto_cuadra: boolean;
  abiertos_antes: { id: string; desde: string; hasta: string }[];
  armados: PropuestaCobroApi[];
  /** Renglones que «Conciliar automáticamente» resuelve, como mínimo. */
  automatico: number;
  grupos: GrupoSugeridoApi[];
  casi_iguales: GrupoSugeridoApi[];
  faltantes: GrupoSugeridoApi[];
  /** `en_banco`: depósitos de ese importe en el banco. `marcar`: conviene marcarlo como repetido. */
  iguales: { movimiento: MovimientoApi; otro: MovimientoApi; en_banco: number; marcar: boolean }[];
  resto: { nombre: string; buscar: string; canal: boolean; entra: boolean; cantidad: number; importe: string }[];
  /** Con qué saldo empezaron, si todavía queda algo sin explicar de antes. */
  comienzo_libro: string | null;
  comienzo_banco: string | null;
}

/** Dónde está un depósito respecto de la conciliación que se mira: «en diciembre de 2025». */
export function dondeEsta(p: ParteCobroApi, desde: string): string {
  if (p.desde === null || p.hasta === null) return "antes del comienzo del libro";
  return p.desde === desde ? "" : `en ${nombrePeriodo(p.desde, p.hasta)}`;
}

/** Los cobros sueltos de un canal en un día: lotes del banco y lo que carga el libro. */
export interface DiaCanalApi {
  canal_id: string;
  canal: string;
  fecha: string;
  renglones: number;
  total_banco: string;
  movimientos: number;
  total_libro: string;
  /** Libro − banco. */
  diferencia: string;
}

/** Pistas de un movimiento del libro que el banco no tiene. */
export interface PistaLibroApi {
  movimiento_id: string;
  parecido_renglon_id: string | null;
  parecido_fecha: string | null;
  parecido_concepto: string;
  parecido_importe: string | null;
  diferencia_parecido: string | null;
  dia: DiaCanalApi | null;
}

/** Pareja del mismo día cuyo importe difiere en unos centavos o pesos. */
export interface CasiIgualApi {
  renglon_id: string;
  fecha: string;
  concepto_banco: string;
  importe_banco: string;
  movimiento_id: string;
  concepto_libro: string;
  importe_libro: string;
  /** Banco − libro. */
  diferencia: string;
}

/** Cobros sueltos de un canal en el banco y en el libro, para conciliarlos por el total. */
export interface CanalDelMesApi {
  canal_id: string;
  nombre: string;
  renglones: number;
  total_banco: string;
  movimientos: number;
  total_libro: string;
  /** Libro − banco de este mes. */
  diferencia: string;
  /** Acumulada de los meses anteriores. */
  diferencia_anterior: string;
}

/** Texto de la diferencia libro − banco de un canal conciliado por el total del mes. */
/** «4.8400» → «4,84». */
export function porcentajeTexto(valor: string): string {
  const [entero = "", decimales = ""] = valor.split(".");
  const limpios = decimales.replace(/0+$/, "");
  return limpios ? `${entero},${limpios}` : entero;
}

/** Qué le falta o le sobra a una comisión que no da su porcentaje; null si coincide o si no se
 * sabe de qué depósito es. */
export function avisoComisionLote(c: ComisionLoteApi): string | null {
  if (c.coincide || c.tasa === null || c.esperada === null) return null;
  const falta = aCentavos(c.esperada) - aCentavos(c.importe);
  const cuanto = pesos(formatearCentavos(falta < 0n ? -falta : falta));
  const base = `No da el porcentaje: al ${porcentajeTexto(c.tasa)} % serían ${pesos(c.esperada)}. El banco cobró ${cuanto} ${falta < 0n ? "de más" : "de menos"}`;
  if (falta < 0n) return `${base}.`;
  const sinComision = Math.round(Number(falta) / Number(c.tasa));
  return `${base}, como si unos ${pesos(`${sinComision}.00`)} no hubieran pagado comisión.`;
}

/** Comisión de un bruto, en centavos, con el porcentaje de la empresa («4.8400»). */
export function comisionEsperada(bruto: bigint, porcentaje: string): bigint {
  const [entero = "", decimales = ""] = porcentaje.split(".");
  const p = BigInt(entero + decimales.padEnd(4, "0").slice(0, 4));
  return (bruto * p + 500_000n) / 1_000_000n;
}

/** Si la diferencia es la comisión de la empresa. Mismo margen que el servidor: un peso o el
 * 0,005 % de lo cobrado, porque la empresa redondea cobro por cobro. */
export function coincideComision(bruto: bigint, comision: bigint, porcentaje: string | null): boolean {
  if (porcentaje === null || bruto <= 0n || comision <= 0n) return false;
  const resto = comisionEsperada(bruto, porcentaje) - comision;
  const absoluto = resto < 0n ? -resto : resto;
  return absoluto <= 100n || absoluto * 20_000n <= bruto;
}

/** Un lote del banco o un cobro del libro, para buscar combinaciones. */
export interface ParaCombinar {
  id: string;
  fecha: string;
  importe: string;
}

/** Qué lotes del banco van con qué cobros del libro.
 *
 * - `exacta`: suman lo mismo (o la diferencia es justo la comisión de la empresa).
 * - `centavos`: uno con uno, casi iguales y con los mismos centavos: parece el mismo cobro con una
 *   parte que falta o sobra.
 * - `cercana`: la menor diferencia entre lo que hay. Con muchos lotes siempre hay alguna cercana por
 *   casualidad: no prueba que vayan juntos. */
export interface Combinacion {
  tipo: "exacta" | "centavos" | "cercana";
  lotes: string[];
  cobros: string[];
  /** Libro − banco, en centavos. */
  diferencia: bigint;
}

const COMBINACION_MAXIMA = 4;
const CANDIDATOS_COMBINACION = 25;

interface Suma {
  ids: string[];
  total: number;
  delDia: boolean;
}

function sumas(items: ParaCombinar[], dia: string): Suma[] {
  const cerca = (f: string) => Math.abs(Date.parse(f) - Date.parse(dia));
  const elegidos = [...items]
    .sort((a, b) => cerca(a.fecha) - cerca(b.fecha))
    .slice(0, CANDIDATOS_COMBINACION)
    .map((x) => ({ id: x.id, centavos: Number(aCentavos(x.importe)), delDia: x.fecha === dia }));
  const salida: Suma[] = [];
  const agregar = (desde: number, ids: string[], total: number, delDia: boolean) => {
    elegidos.slice(desde).forEach((x, i) => {
      const suma = { ids: [...ids, x.id], total: total + x.centavos, delDia: delDia || x.delDia };
      salida.push(suma);
      if (suma.ids.length < COMBINACION_MAXIMA) agregar(desde + i + 1, suma.ids, suma.total, suma.delDia);
    });
  };
  agregar(0, [], 0, false);
  return salida;
}

/** La mejor combinación que incluya algo de ese día: un cobro con hasta 4 lotes, o un lote con hasta
 * 4 cobros. `descuenta`: la empresa acredita menos de lo cobrado; ahí solo vale lo exacto o lo que
 * explica su porcentaje, porque una diferencia chica no quiere decir nada. */
export function proponerCombinacion(
  lotes: ParaCombinar[],
  cobros: ParaCombinar[],
  dia: string,
  descuenta = false,
  porcentaje: string | null = null,
): Combinacion | null {
  const deLotes = sumas(lotes, dia);
  const deCobros = sumas(cobros, dia);
  const unLote = deLotes.filter((s) => s.ids.length === 1);
  const unCobro = deCobros.filter((s) => s.ids.length === 1);
  const mejor: Partial<Record<Combinacion["tipo"], { c: Combinacion; orden: number }>> = {};
  const probar = (l: Suma, c: Suma) => {
    if (!l.delDia && !c.delDia) return;
    const diferencia = c.total - l.total;
    const partes = l.ids.length + c.ids.length;
    const unoAUno = partes === 2;
    let tipo: Combinacion["tipo"];
    if (
      diferencia === 0 ||
      (descuenta && unoAUno && coincideComision(BigInt(c.total), BigInt(diferencia), porcentaje))
    )
      tipo = "exacta";
    else if (descuenta) return;
    else if (unoAUno && diferencia % 100 === 0 && Math.abs(diferencia) * 100 <= c.total) tipo = "centavos";
    else tipo = "cercana";
    // Lo exacto, con la menor cantidad de partes; lo demás, con la menor diferencia.
    const orden = tipo === "exacta" ? partes : Math.abs(diferencia) + partes / 100;
    const actual = mejor[tipo];
    if (!actual || orden < actual.orden)
      mejor[tipo] = { orden, c: { tipo, lotes: l.ids, cobros: c.ids, diferencia: BigInt(diferencia) } };
  };
  for (const c of unCobro) for (const l of deLotes) probar(l, c);
  for (const l of unLote) for (const c of deCobros) if (c.ids.length > 1) probar(l, c);
  return (mejor.exacta ?? mejor.centavos ?? mejor.cercana)?.c ?? null;
}

/** `descuenta`: la empresa deposita menos de lo cobrado; si deposita el total, no hay comisión ahí. */
export function explicarDiferenciaCanal(diferencia: string, descuenta: boolean): string {
  const n = Number(diferencia);
  if (n > 0)
    return `el libro tiene más: cobrado y todavía no acreditado${descuenta ? ", o la comisión descontada" : ""}`;
  if (n < 0) return "el banco acreditó más: cobros de otros días";
  return "coinciden";
}

export interface ResumenConciliacionApi {
  saldo_libro: string;
  ingresos_pendientes: string;
  egresos_pendientes: string;
  saldo_ajustado: string;
  saldo_extracto: string;
  diferencia: string;
  renglones_extracto: string;
  extracto_cuadra: boolean;
  concilia: boolean;
  /** Canales conciliados por el total del mes: libro − banco acumulado. */
  diferencias_canal: string;
}

export interface ConciliacionApi {
  id: string;
  cuenta_id: string;
  cuenta: string;
  denominacion: string;
  fecha_inicio_libro: string;
  desde: string;
  hasta: string;
  saldo_inicial: string;
  saldo_final: string;
  cerrado: boolean;
  cerrado_por: string | null;
  cerrado_en: string | null;
  creado_por: string;
  tolerancia_dias: number;
  puede_operar: boolean;
  renglones: RenglonApi[];
  pendientes: MovimientoApi[];
  resumen: ResumenConciliacionApi;
  tolerancia_importe: string;
  /** El libro del período viene del sistema anterior: registrar la recaudación la duplicaría. */
  libro_importado: boolean;
  casi_iguales: CasiIgualApi[];
  canales_mes: CanalDelMesApi[];
  pistas_libro: PistaLibroApi[];
  /** Canal de cada cobro pendiente del libro (id del movimiento → id del canal). */
  canal_libro: Record<string, string>;
  liquidaciones: LiquidacionCanalApi[];
  /** En el libro hasta este período; el banco los registró en uno posterior, ya conciliados ahí. */
  conciliados_despues: MovimientoApi[];
  /** Períodos anteriores todavía abiertos: se cierran antes que este. */
  abiertos_antes: PeriodoAbiertoApi[];
  /** Fechas anteriores del libro que no están en ninguna conciliación. */
  huecos_antes: { desde: string; hasta: string }[];
  puede_corregir_libro: boolean;
  saldo_inicial_libro: string;
}

/** Una liquidación de la bandeja (subida a mano o por correo) de un canal. */
export interface LiquidacionCanalApi {
  canal_id: string;
  mensaje_id: string;
  asunto: string;
  recibido_en: string | null;
  adjuntos: { id: string; nombre: string; tipo: string }[];
  /** El cuerpo del correo (los avisos diarios traen el detalle ahí). */
  texto: string;
}

// --- Caja ----------------------------------------------------------------------------------------

export interface AccesoCajaApi {
  ve: boolean;
  opera: boolean;
  administra: boolean;
  hoy: string;
  proximo_recibo: number;
}

export interface ItemCajaApi {
  id: string;
  nombre: string;
  activo: boolean;
  /** Solo conceptos: código de tributo de la boleta de Rentas («03»). */
  codigo_boleta?: string | null;
  /** Solo conceptos: ramo para la cuenta puente de tarjetas. */
  ramo?: string | null;
  /** Solo conceptos: importe fijo de una boleta de un solo vencimiento (un sellado). */
  importe_boleta?: string | null;
  /** Solo conceptos: rubros de aranceles de Rentas que se cobran con él. */
  rubros?: string[];
}

/** Liquidación de aranceles de Rentas lista para cobrar (no guarda nada). */
export interface LiquidacionLeidaApi {
  id: string;
  numero: string;
  contribuyente: string;
  documento: string;
  /** «Nomenclatura catastral …», «N.º de comercio …» o vacío. */
  objeto: string;
  vence_el: string;
  importe: string;
  renglones: { concepto_id: string; concepto: string; detalle: string; importe: string }[];
}

/** Lo que dice el código de barras de una boleta de Rentas (no guarda nada). */
export interface BoletaLeidaApi {
  codigo: string;
  numero: string;
  tributo: string;
  importe_1: string;
  vencimiento_1: string;
  importe_2: string | null;
  vencimiento_2: string | null;
  importe: string;
  vencimiento: string;
  detalle: string;
  concepto_id: string | null;
  concepto: string | null;
  recibo_anterior: string | null;
}

export const RAMOS_CONCEPTO: { valor: string; etiqueta: string }[] = [
  { valor: "inmuebles", etiqueta: "Inmuebles" },
  { valor: "comercio", etiqueta: "Comercio" },
  { valor: "varios", etiqueta: "Varios" },
];

export interface DiaBreveApi {
  id: string;
  caja_id: string;
  caja: string;
  fecha: string;
  cerrada: boolean;
  fondo_inicial: string;
  efectivo_contado: string | null;
  diferencia: string | null;
  abierta_por: string;
  cerrada_por: string | null;
}

export interface EstadoCajaApi {
  id: string;
  nombre: string;
  activa: boolean;
  abierta: DiaBreveApi | null;
  ultima_cerrada: DiaBreveApi | null;
  cheques_en_cartera: number;
}

export interface HistorialCajaApi extends DiaBreveApi {
  cobrado: string;
  cobros: number;
}

export interface CobroApi {
  id: string;
  recibo: string;
  fecha: string;
  contribuyente: string;
  documento: string;
  medio: "efectivo" | "cheque" | "tarjeta" | "transferencia";
  medio_etiqueta: string;
  cheque_banco: string;
  cheque_numero: string;
  /** Tarjeta (marca, clase, cupón, posnet) o transferencia (cuenta, operación). */
  medio_detalle: string;
  importe: string;
  depositado: boolean;
  anulado: boolean;
  motivo_anulacion: string;
  creado_por: string;
  creado_en: string;
  lineas: {
    concepto_id: string;
    concepto: string;
    detalle: string;
    importe: string;
    boleta: string;
  }[];
}

export interface ReciboApi extends CobroApi {
  caja: string;
}

export interface DepositoApi {
  id: string;
  cuenta_id: string;
  cuenta: string;
  fecha: string;
  comprobante: string;
  efectivo: string;
  cheques: string;
  importe: string;
  anulado: boolean;
  motivo_anulacion: string;
  creado_por: string;
}

export interface JornadaApi {
  id: string;
  caja_id: string;
  caja: string;
  fecha: string;
  cerrada: boolean;
  abierta_por: string;
  abierta_en: string;
  motivo_fondo: string;
  cerrada_por: string | null;
  cerrada_en: string | null;
  motivo_diferencia: string;
  puede_operar: boolean;
  cobros: CobroApi[];
  depositos: DepositoApi[];
  arqueo: {
    fondo_inicial: string;
    cobrado_efectivo: string;
    depositado_efectivo: string;
    esperado: string;
    contado: string | null;
    diferencia: string | null;
  };
  cobrado_cheques: string;
  cobrado_tarjeta: string;
  cobrado_transferencia: string;
  cobrado_total: string;
  por_concepto: { concepto: string; importe: string }[];
  cartera: {
    cobro_id: string;
    recibo: string;
    fecha: string;
    banco: string;
    numero: string;
    importe: string;
  }[];
}

// --- Funciones puras -----------------------------------------------------------------------------

/** Importe de la API («-1500.00») a centavos, sin coma flotante. */
export function aCentavos(valor: string): bigint {
  const negativo = valor.trim().startsWith("-");
  const [e = "0", d = ""] = valor.trim().replace("-", "").split(".");
  const c = BigInt(e || "0") * 100n + BigInt(`${d}00`.slice(0, 2));
  return negativo ? -c : c;
}

/** Suma importes de la API y devuelve el total con punto decimal («1234.50»). */
export function sumar(valores: string[]): string {
  const total = valores.reduce((acc, v) => acc + aCentavos(v), 0n);
  const negativo = total < 0n;
  const abs = negativo ? -total : total;
  return `${negativo ? "-" : ""}${abs / 100n}.${(abs % 100n).toString().padStart(2, "0")}`;
}

/** El importe con el signo cambiado («-12.50» ↔ «12.50»). */
export function negar(valor: string): string {
  return formatearCentavos(-aCentavos(valor));
}

export function formatearCentavos(total: bigint): string {
  const negativo = total < 0n;
  const abs = negativo ? -total : total;
  return `${negativo ? "-" : ""}${abs / 100n}.${(abs % 100n).toString().padStart(2, "0")}`;
}

/** Color del importe: verde si entra plata, rojo si sale. */
export function claseSentido(valor: string): string {
  return valor.trim().startsWith("-") ? "text-error" : "text-exito";
}

/** Primer día del mes de una fecha `aaaa-mm-dd`. */
export function primeroDelMes(fecha: string): string {
  return `${fecha.slice(0, 7)}-01`;
}

/** Fecha `aaaa-mm-dd` válida o null (para leer filtros de la URL). */
export function fechaValida(texto: string | undefined): string | null {
  if (!texto || !/^\d{4}-\d{2}-\d{2}$/.test(texto)) return null;
  const d = new Date(`${texto}T12:00:00Z`);
  return Number.isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== texto
    ? null
    : texto;
}

// --- Vínculos contables y asientos propuestos --------------------------------------------------

export interface CuentaContableApi {
  /** `cuenta:<uuid>` (cuenta patrimonial) o `partida:<código>` (partida presupuestaria). */
  id: string;
  /** «Cuentas patrimoniales», «Partidas de recursos» o «Partidas de gastos». */
  grupo: string;
  codigo: string;
  nombre: string;
  vigente: boolean;
}

export interface VinculoApi {
  /** `banco:<id>`, `tipo:<tipo>` o `retencion:<id>`. */
  clave: string;
  grupo: string;
  nombre: string;
  cuenta: CuentaContableApi | null;
}

export interface VinculosApi {
  filas: VinculoApi[];
  /** Para elegir: cuentas patrimoniales imputables y activas, y partidas activas. */
  cuentas: CuentaContableApi[];
  puede_editar: boolean;
}

export interface LineaAsientoApi {
  que: string;
  /** «1.1.1.02 Banco San Juan cta. cte.»; null si falta vincular. */
  cuenta: string | null;
  debe: string;
  haber: string;
}

export interface AsientoApi {
  movimiento_id: string;
  fecha: string;
  concepto: string;
  tipo: string;
  conciliado: boolean;
  completo: boolean;
  balanceado: boolean;
  debe: string;
  haber: string;
  lineas: LineaAsientoApi[];
  /** Lo que falta además de las cuentas (por ejemplo, el bruto de la liquidación). */
  aviso: string;
  /** «15/2026» si Contaduría ya lo pasó al libro diario. */
  en_diario: string | null;
}

export interface AsientosApi {
  asientos: AsientoApi[];
  sin_asiento: string[];
  faltan: string[];
}

/** Agrupa las filas en el orden en que llegan (cuentas bancarias, movimientos, retenciones). */
export function porGrupo<T extends { grupo: string }>(
  filas: T[],
): [string, T[]][] {
  const grupos = new Map<string, T[]>();
  for (const f of filas)
    grupos.set(f.grupo, [...(grupos.get(f.grupo) ?? []), f]);
  return [...grupos.entries()];
}

// --- Recaudación por canal -----------------------------------------------------------------------

export interface CanalApi {
  id: string;
  nombre: string;
  /** Frases separadas por punto y coma. */
  frases_credito: string;
  frases_comision: string;
  /** Cómo figuran sus cobros en el libro banco (para conciliar por el total del mes). */
  frases_libro: string;
  acredita: "bruto" | "neto";
  acredita_etiqueta: string;
  /** Lo que descuenta la empresa, con IVA («4.8400»); null si varía o no se sabe. */
  porcentaje: string | null;
  /** De la comisión que se debita aparte, sin IVA («1,15; 2,15»); vacío si no se controla. */
  tasas_comision: string;
  activo: boolean;
  actualizado_por: string;
  actualizado_en: string;
}

export interface CanalesApi {
  canales: CanalApi[];
  puede_editar: boolean;
  acredita: { valor: string; etiqueta: string }[];
}

export interface FilaComisionApi {
  fecha: string;
  banco: string;
  concepto: string;
  comprobante: string;
  importe: string;
  como: string;
  movimiento_id: string;
  /** De qué depósito es, si el canal tiene porcentajes cargados. */
  lote: ComisionLoteApi | null;
}

export interface ComisionesApi {
  desde: string;
  hasta: string;
  canales: { canal: string; total: string; filas: FilaComisionApi[] }[];
  total: string;
  /** Recaudaciones de canales que acreditan el neto que todavía no tienen el bruto cargado. */
  sin_bruto: number;
  /** Conciliaciones de empresas que descuentan, con diferencia no registrada como comisión. */
  sin_registrar: number;
  /** Por empresa, contra el libro del sistema anterior (vacío si el mes no viene de ahí). */
  control: ControlCanalApi[];
  /** Las «Comisiones Bancarias» de ese libro en el mes. */
  cargadas: { fecha: string; banco: string; importe: string; canal: string }[];
}

export interface ControlCanalApi {
  canal: string;
  porcentaje: string | null;
  cobrado: string;
  esperada: string | null;
  registrada: string;
  cargada: string | null;
}

/** Tipos del libro que llevan canal de recaudación. */
export const TIPOS_CON_CANAL = ["recaudacion", "comision_recaudacion"];

/** «2026-11» → [2026, 11]; null si no es un mes válido. */
export function leerMes(valor: string | undefined): [number, number] | null {
  const m = /^(\d{4})-(\d{2})$/.exec(valor ?? "");
  if (!m) return null;
  const anio = Number(m[1]);
  const mes = Number(m[2]);
  return anio >= 2000 && anio <= 2100 && mes >= 1 && mes <= 12 ? [anio, mes] : null;
}

// --- Tarjetas con cuenta puente --------------------------------------------------------------

export interface OpcionTarjetaApi {
  valor: string;
  etiqueta: string;
}

export interface CobroTarjetaApi {
  id: string;
  fecha: string;
  clase: string;
  clase_etiqueta: string;
  ramo: string;
  ramo_etiqueta: string;
  tarjeta: string;
  importe: string;
  detalle: string;
  /** Nace de un recibo de la caja: se anula desde la caja. */
  de_caja?: boolean;
  anulado: boolean;
  motivo_anulacion: string;
  lineas: { que: string; cuenta: string | null; debe: string; haber: string }[];
  en_diario: string | null;
}

export interface LiquidacionTarjetaApi {
  id: string;
  numero: string;
  tarjeta: string;
  clase: string;
  clase_etiqueta: string;
  fecha_operacion: string;
  fecha_pago: string;
  cuenta_id: string;
  banco: string;
  bruto: string;
  arancel: string;
  iva: string;
  otros: string;
  neto: string;
  anulado: boolean;
  motivo_anulacion: string;
  acreditacion: string | null;
  acreditacion_id: string | null;
  aviso: string;
}

export interface AcreditableApi {
  id: string;
  cuenta_id: string;
  fecha: string;
  descripcion: string;
  importe: string;
  vinculado: string;
}

export interface TarjetasApi {
  desde: string;
  hasta: string;
  cobros: CobroTarjetaApi[];
  liquidaciones: LiquidacionTarjetaApi[];
  sin_acreditar: LiquidacionTarjetaApi[];
  acreditables: AcreditableApi[];
  puente: {
    fecha: string;
    clase: string;
    clase_etiqueta: string;
    cobrado: string;
    liquidado: string;
    diferencia: string;
  }[];
  pendiente: { clase: string; clase_etiqueta: string; anterior: string; al_cierre: string }[];
  cuentas: { id: string; nombre: string }[];
  clases: OpcionTarjetaApi[];
  ramos: OpcionTarjetaApi[];
  faltan: string[];
  puede_operar: boolean;
}

/** Importe escrito por el usuario («1.234,56», «1234.56») a centavos, o null si no se entiende. */
export function leerCentavos(texto: string): bigint | null {
  let t = texto.trim().replace(/\s|\$/g, "");
  if (t === "") return 0n;
  if (t.includes(",") && t.includes(".")) {
    t = t.lastIndexOf(",") > t.lastIndexOf(".") ? t.replace(/\./g, "").replace(",", ".") : t.replace(/,/g, "");
  } else if (t.includes(",")) {
    t = t.replace(/\./g, "").replace(",", ".");
  } else if (/^\d{1,3}(\.\d{3})+$/.test(t)) {
    t = t.replace(/\./g, "");
  }
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null;
  return aCentavos(t);
}

/** Centavos a texto de la API («1234.50»). */
export function deCentavos(c: bigint): string {
  const negativo = c < 0n;
  const abs = negativo ? -c : c;
  return `${negativo ? "-" : ""}${abs / 100n}.${(abs % 100n).toString().padStart(2, "0")}`;
}

// --- Colectores ----------------------------------------------------------------------------------

export interface ColectorApi {
  id: string;
  numero: number;
  nombre: string;
  porcentaje: string;
  activo: boolean;
}

export interface RendicionApi {
  id: string;
  fecha: string;
  colector: string;
  colector_id: string;
  ramo: string;
  ramo_etiqueta: string;
  destino: string;
  destino_etiqueta: string;
  banco: string;
  importe: string;
  porcentaje: string;
  comision: string;
  detalle: string;
  anulado: boolean;
  motivo_anulacion: string;
  lineas: { que: string; cuenta: string | null; debe: string; haber: string }[];
  en_diario: number | null;
  conciliado: boolean;
}

export interface ColectoresApi {
  desde: string;
  hasta: string;
  colectores: ColectorApi[];
  rendiciones: RendicionApi[];
  comisiones: { colector: string; numero: number; recaudado: string; comision: string; rendiciones: number }[];
  total_recaudado: string;
  total_comision: string;
  cuentas: { id: string; nombre: string }[];
  ramos: OpcionTarjetaApi[];
  destinos: OpcionTarjetaApi[];
  faltan: string[];
  puede_operar: boolean;
  puede_editar: boolean;
}

/** Porcentaje de la API («10.00») para mostrar («10 %», «7,5 %»). */
export function porcentaje(valor: string): string {
  const n = Number(valor);
  if (!Number.isFinite(n)) return valor;
  return `${n.toLocaleString("es-AR", { maximumFractionDigits: 2 })} %`;
}

// --- Parte de Tesorería: transferencias y QR -----------------------------------------------------

export interface CreditoParteApi {
  id: string;
  cuenta_id: string;
  fecha: string;
  concepto: string;
  tipo_etiqueta: string;
  importe: string;
  cobrado: string;
}

export interface ParteApi {
  id: string;
  fecha: string;
  cuenta_id: string;
  cuenta: string;
  medio: string;
  medio_etiqueta: string;
  detalle: string;
  ramos: { ramo: string; etiqueta: string; importe: string }[];
  total: string;
  confirmado: string;
  diferencia: string;
  aviso: string;
  creditos: CreditoParteApi[];
  lineas: { que: string; cuenta: string | null; debe: string; haber: string }[];
  en_diario: number | null;
  anulado: boolean;
  motivo_anulacion: string;
}

export interface PartesApi {
  desde: string;
  hasta: string;
  partes: ParteApi[];
  pendientes: ParteApi[];
  candidatos: CreditoParteApi[];
  cuentas: { id: string; nombre: string }[];
  medios: OpcionTarjetaApi[];
  ramos: OpcionTarjetaApi[];
  faltan: string[];
  puede_operar: boolean;
}

// --- Correo de liquidaciones -----------------------------------------------------------------------

export interface CorreoConfigApi {
  servidor: string;
  puerto: number;
  usuario: string;
  tiene_clave: boolean;
  carpetas: string[];
  frases: string[];
  hora: string;
  activo: boolean;
  ultima_lectura_en: string | null;
  ultimo_resultado: string;
  ultimo_ok: boolean | null;
  actualizado_en: string | null;
  actualizado_por: string | null;
  programada: boolean;
  hay_clave_servidor: boolean;
  administra: boolean;
  opera: boolean;
}

export interface AdjuntoCorreoApi {
  id: string;
  nombre: string;
  tipo: string;
  tamanio: number;
}

export interface MensajeCorreoApi {
  id: string;
  carpeta: string;
  remitente: string;
  asunto: string;
  recibido_en: string | null;
  leido_en: string;
  estado: 'pendiente' | 'revisado' | 'descartado';
  estado_etiqueta: string;
  nota: string;
  revisado_por: string | null;
  revisado_en: string | null;
  omitidos: string[];
  adjuntos: AdjuntoCorreoApi[];
  texto: string | null;
}

export interface BandejaCorreoApi {
  mensajes: MensajeCorreoApi[];
  pendientes: number;
  opera: boolean;
}

/** Tamaño de un adjunto, legible (por ejemplo «245 KB»). */
export function tamanio(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`;
}

/** Primer y último día del mes (`mes` de 1 a 12), en `aaaa-mm-dd`. */
export function rangoDelMes(
  anio: number,
  mes: number,
): { desde: string; hasta: string } {
  const ultimo = new Date(Date.UTC(anio, mes, 0)).getUTCDate();
  const mm = String(mes).padStart(2, "0");
  return {
    desde: `${anio}-${mm}-01`,
    hasta: `${anio}-${mm}-${String(ultimo).padStart(2, "0")}`,
  };
}

/** Mes `aaaa-mm` si el período es exactamente un mes completo; si no, null. */
export function mesCompleto(desde: string, hasta: string): string | null {
  if (desde.slice(0, 7) !== hasta.slice(0, 7)) return null;
  const r = rangoDelMes(Number(desde.slice(0, 4)), Number(desde.slice(5, 7)));
  return r.desde === desde && r.hasta === hasta ? desde.slice(0, 7) : null;
}

/** Filtros de búsqueda del libro banco (vienen de la URL). */
export interface FiltroLibro {
  /** Texto a buscar en concepto o comprobante. */
  texto: string;
  /** Etiqueta del tipo de movimiento («» = todos). */
  tipo: string;
  estado: "" | "sin_conciliar" | "conciliado" | "anulado";
  /** Importe exacto, sin signo, como lo escribe el usuario («543.149,50»). */
  importe: string;
}

function sinAcentos(t: string): string {
  return t
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

/** Movimientos del libro que cumplen los filtros. Un importe ilegible no filtra nada. */
export function filtrarMovimientos(
  movimientos: MovimientoApi[],
  f: FiltroLibro,
): MovimientoApi[] {
  const texto = sinAcentos(f.texto.trim());
  const importe = f.importe.trim()
    ? leerCentavos(f.importe.replace("-", ""))
    : null;
  return movimientos.filter((m) => {
    if (texto && !sinAcentos(`${m.concepto} ${m.comprobante}`).includes(texto))
      return false;
    if (f.tipo && m.tipo_etiqueta !== f.tipo) return false;
    if (f.estado === "anulado" && !m.anulado) return false;
    if (f.estado === "conciliado" && (m.anulado || !m.conciliado)) return false;
    if (f.estado === "sin_conciliar" && (m.anulado || m.conciliado))
      return false;
    if (importe !== null && aCentavos(m.importe.replace("-", "")) !== importe)
      return false;
    return true;
  });
}

/** Un día del libro banco: sus movimientos, lo que entró y salió y el saldo al cierre. */
export interface DiaLibro {
  fecha: string;
  movimientos: MovimientoApi[];
  /** Suma de los ingresos no anulados de los movimientos mostrados. */
  entro: string;
  /** Suma de los egresos no anulados de los movimientos mostrados (negativa). */
  salio: string;
  /** Saldo del libro al terminar el día (sobre todos los movimientos, no solo los filtrados). */
  saldo_cierre: string | null;
}

/** Agrupa por fecha los movimientos mostrados; el saldo al cierre sale de todos los del día. */
export function agruparPorDia(mostrados: MovimientoApi[], todos: MovimientoApi[]): DiaLibro[] {
  const cierre = new Map<string, string>();
  for (const m of todos) if (m.saldo !== null) cierre.set(m.fecha, m.saldo);
  const dias: DiaLibro[] = [];
  for (const m of mostrados) {
    let dia = dias[dias.length - 1];
    if (!dia || dia.fecha !== m.fecha) {
      dia = { fecha: m.fecha, movimientos: [], entro: "0.00", salio: "0.00", saldo_cierre: cierre.get(m.fecha) ?? null };
      dias.push(dia);
    }
    dia.movimientos.push(m);
    if (m.anulado) continue;
    if (aCentavos(m.importe_con_signo) >= 0n) dia.entro = sumar([dia.entro, m.importe_con_signo]);
    else dia.salio = sumar([dia.salio, m.importe_con_signo]);
  }
  return dias;
}

/** Asiento de un movimiento del libro banco (`GET /contabilidad/tesoreria/movimientos/{id}/asiento`). */
export interface AsientoMovimientoApi {
  movimiento_id: string;
  estado: "diario" | "propuesto" | "sin_asiento";
  motivo: string;
  diario: {
    id: string;
    ejercicio: number;
    numero: number;
    fecha: string;
    concepto: string;
    origen_etiqueta: string;
    anulado: boolean;
    lineas: { cuenta_id: string; cuenta: string; debe: string; haber: string; detalle: string }[];
  } | null;
  propuesto: { que: string; cuenta: string | null; debe: string; haber: string }[] | null;
  completo: boolean;
  faltan: string[];
  aviso: string;
}

/** Filtros de la pantalla de conciliación (vienen de la URL). */
export interface FiltroConciliacion {
  /** Por defecto solo los renglones sin conciliar. */
  estado: "sin_conciliar" | "conciliado" | "todos";
  texto: string;
  importe: string;
  desde: string;
  hasta: string;
}

/** Lee los filtros de la conciliación; un estado desconocido o vacío vale «sin conciliar». */
export function leerFiltroConciliacion(p: Record<string, string>): FiltroConciliacion {
  const estado = p.estado === "conciliado" || p.estado === "todos" ? p.estado : "sin_conciliar";
  return {
    estado,
    texto: (p.texto ?? "").slice(0, 100),
    importe: (p.importe ?? "").slice(0, 30),
    desde: fechaValida(p.desde) ?? "",
    hasta: fechaValida(p.hasta) ?? "",
  };
}

function cumpleBusqueda(
  x: { fecha: string; concepto: string; comprobante: string; importe: string },
  f: FiltroConciliacion,
): boolean {
  const texto = sinAcentos(f.texto.trim());
  if (texto && !sinAcentos(`${x.concepto} ${x.comprobante}`).includes(texto)) return false;
  const importe = f.importe.trim() ? leerCentavos(f.importe.replace("-", "")) : null;
  if (importe !== null && aCentavos(x.importe.replace("-", "")) !== importe) return false;
  if (f.desde && x.fecha < f.desde) return false;
  if (f.hasta && x.fecha > f.hasta) return false;
  return true;
}

/** Renglones del extracto que cumplen los filtros. */
export function filtrarRenglones<T extends { fecha: string; concepto: string; comprobante: string; importe: string; grupo_id: string | null }>(
  renglones: T[],
  f: FiltroConciliacion,
): T[] {
  return renglones.filter((x) => {
    if (f.estado === "sin_conciliar" && x.grupo_id !== null) return false;
    if (f.estado === "conciliado" && x.grupo_id === null) return false;
    return cumpleBusqueda(x, f);
  });
}

/** Partidas pendientes del libro (todas sin cruzar) que cumplen la búsqueda (texto, importe, fecha). */
export function filtrarPendientes(movimientos: MovimientoApi[], f: FiltroConciliacion): MovimientoApi[] {
  return movimientos.filter((m) => cumpleBusqueda(m, f));
}

// --- Diferencias para revisar ---

export interface ItemDiferenciaApi {
  id: string;
  fecha: string;
  concepto: string;
  comprobante: string;
  /** Con signo. */
  importe: string;
}

/** Lo que quedó sin explicar al conciliar los cobros de una empresa (libro − banco). */
export interface DiferenciaApi {
  id: string;
  cuenta_id: string;
  cuenta: string;
  conciliacion_id: string;
  desde: string;
  hasta: string;
  periodo_cerrado: boolean;
  fecha: string;
  canal: string;
  clase: "revisar" | "comision" | "comisiones_banco" | "resto" | "repetido";
  clase_etiqueta: string;
  importe: string;
  puede_ser_comision: boolean;
  nota: string;
  conciliado_por: string;
  conciliado_en: string;
  automatico: boolean;
  banco: ItemDiferenciaApi[];
  libro: ItemDiferenciaApi[];
}

export interface RevisionDiferenciaApi {
  id: string;
  cuenta: string;
  como: "conciliada" | "cruzada" | "libro";
  como_etiqueta: string;
  total: string;
  resto: string;
  nota: string;
  revisado_por: string;
  revisado_en: string;
  deshacible: boolean;
  diferencias: DiferenciaApi[];
  banco: ItemDiferenciaApi[];
  libro: ItemDiferenciaApi[];
}

export interface DiferenciasApi {
  pendientes: DiferenciaApi[];
  revisadas: RevisionDiferenciaApi[];
  total: string;
  cuentas: { valor: string; etiqueta: string }[];
  canales: string[];
  clases: { valor: string; etiqueta: string }[];
  opera: boolean;
}

export interface OpcionesDiferenciaApi {
  total: string;
  candidatos: (ItemDiferenciaApi & { es_banco: boolean; resto: string })[];
  /** El libro de esos meses viene del sistema anterior: puede traerlo ya cargado. */
  libro_anterior: boolean;
  comisiones_cargadas: ItemDiferenciaApi[];
}

/** Las diferencias juntas por cuenta y período, en el orden en que vienen. */
export function porPeriodo(lista: DiferenciaApi[]): { clave: string; items: DiferenciaApi[]; total: string }[] {
  const grupos = new Map<string, DiferenciaApi[]>();
  for (const x of lista) grupos.set(x.conciliacion_id, [...(grupos.get(x.conciliacion_id) ?? []), x]);
  return [...grupos].map(([clave, items]) => ({ clave, items, total: sumar(items.map((x) => x.importe)) }));
}

/** Lo que queda de `total` si se elige eso del banco (resta) y del libro (suma). */
export function restoDiferencia(total: string, elegidos: { importe: string; es_banco: boolean }[]): string {
  return sumar([total, ...elegidos.map((x) => (x.es_banco ? negar(x.importe) : x.importe))]);
}
