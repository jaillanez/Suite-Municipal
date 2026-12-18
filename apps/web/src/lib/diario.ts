/** Tipos de la API del libro diario, libro mayor y balance de sumas y saldos, y funciones puras. */

import { aCentavos, fechaValida } from './bancos';
import { aDecimal } from './presupuesto';

export interface AccesoDiarioApi {
  ve: boolean;
  registra: boolean;
  /** Hoy en San Juan (`aaaa-mm-dd`). */
  hoy: string;
}

export interface CuentaDiarioApi {
  /** `cuenta:<uuid>` (cuenta patrimonial) o `partida:<código>`. */
  id: string;
  grupo: string;
  codigo: string;
  nombre: string;
  vigente: boolean;
}

export interface LineaDiarioApi {
  cuenta_id: string;
  cuenta: string;
  debe: string;
  haber: string;
  detalle: string;
}

export interface AsientoDiarioApi {
  id: string;
  ejercicio: number;
  numero: number;
  fecha: string;
  concepto: string;
  origen: 'manual' | 'banco' | 'contraasiento';
  origen_etiqueta: string;
  movimiento_id: string | null;
  total: string;
  anulado: boolean;
  motivo_anulacion: string;
  anulado_por: string | null;
  anulado_en: string | null;
  /** «15/2026»: el contraasiento que lo anuló. */
  anulado_por_numero: string | null;
  /** En un contraasiento: el asiento que anula. */
  anula_numero: string | null;
  creado_por: string;
  creado_en: string;
  lineas: LineaDiarioApi[];
}

export interface DiarioApi {
  desde: string;
  hasta: string;
  asientos: AsientoDiarioApi[];
  debe: string;
  haber: string;
  recortado: boolean;
}

export interface PropuestoApi {
  movimiento_id: string;
  fecha: string;
  concepto: string;
  tipo: string;
  conciliado: boolean;
  completo: boolean;
  balanceado: boolean;
  importe: string;
  faltan: string[];
  lineas: { que: string; cuenta: string | null; debe: string; haber: string }[];
  en_diario: { id: string; numero: string } | null;
}

export interface PendientesApi {
  cuenta: string;
  desde: string;
  hasta: string;
  propuestos: PropuestoApi[];
  sin_asiento: string[];
  faltan: string[];
  movimiento_anulado: { id: string; numero: string }[];
}

export interface CobroPropuestoApi {
  cobro_id: string;
  fecha: string;
  concepto: string;
  completo: boolean;
  importe: string;
  faltan: string[];
  lineas: PropuestoApi['lineas'];
  en_diario: PropuestoApi['en_diario'];
}

export interface PendientesTarjetasApi {
  desde: string;
  hasta: string;
  propuestos: CobroPropuestoApi[];
  faltan: string[];
  cobro_anulado: { id: string; numero: string }[];
}

export interface RendicionPropuestaApi extends Omit<CobroPropuestoApi, 'cobro_id'> {
  rendicion_id: string;
}

export interface PendientesColectoresApi {
  desde: string;
  hasta: string;
  propuestos: RendicionPropuestaApi[];
  faltan: string[];
  rendicion_anulada: { id: string; numero: string }[];
}

export interface PartePropuestoApi extends Omit<CobroPropuestoApi, 'cobro_id'> {
  parte_id: string;
  aviso: string;
}

export interface PendientesPartesApi {
  desde: string;
  hasta: string;
  propuestos: PartePropuestoApi[];
  faltan: string[];
  parte_anulado: { id: string; numero: string }[];
}

export interface MayorApi {
  cuenta: CuentaDiarioApi;
  desde: string;
  hasta: string;
  saldo_anterior: string;
  renglones: {
    asiento_id: string;
    numero: string;
    fecha: string;
    concepto: string;
    detalle: string;
    anulado: boolean;
    debe: string;
    haber: string;
    saldo: string;
  }[];
  debe: string;
  haber: string;
  saldo_final: string;
}

export interface BalanceApi {
  desde: string;
  hasta: string;
  renglones: {
    id: string;
    grupo: string;
    codigo: string;
    nombre: string;
    debe: string;
    haber: string;
    saldo_deudor: string;
    saldo_acreedor: string;
  }[];
  debe: string;
  haber: string;
  saldo_deudor: string;
  saldo_acreedor: string;
  cuadra: boolean;
}

/** Período elegido en la URL, o por defecto: del 1 de enero del año de `hoy` hasta `hoy`. */
export function periodo(hoy: string, desde?: string, hasta?: string): { desde: string; hasta: string } {
  return {
    desde: fechaValida(desde) ?? `${hoy.slice(0, 4)}-01-01`,
    hasta: fechaValida(hasta) ?? hoy,
  };
}

/** Saldo con su lado: `"-150.00"` → `$ 150,00 (acreedor)`; cero → `$ 0,00`. */
export function ladoSaldo(valor: string): 'deudor' | 'acreedor' | null {
  const c = aCentavos(valor);
  if (c === 0n) return null;
  return c > 0n ? 'deudor' : 'acreedor';
}

export function sinSigno(valor: string): string {
  return valor.trim().replace(/^-/, '');
}

export interface LineaFormulario {
  cuenta: string;
  debe: string;
  haber: string;
  detalle: string;
}

export interface TotalesFormulario {
  debe: bigint;
  haber: bigint;
  /** Líneas con un importe que no se entiende (texto mal escrito). */
  invalidas: number[];
}

/** Totales en centavos de las líneas que se están cargando (importes escritos como `1.234,56`). */
export function totalesFormulario(lineas: LineaFormulario[]): TotalesFormulario {
  let debe = 0n;
  let haber = 0n;
  const invalidas: number[] = [];
  lineas.forEach((l, i) => {
    for (const [texto, lado] of [
      [l.debe, 'debe'],
      [l.haber, 'haber'],
    ] as const) {
      if (!texto.trim()) continue;
      const d = aDecimal(texto);
      if (d === null) {
        invalidas.push(i + 1);
        continue;
      }
      if (lado === 'debe') debe += aCentavos(d);
      else haber += aCentavos(d);
    }
  });
  return { debe, haber, invalidas: [...new Set(invalidas)] };
}

/** Centavos → `"1234.50"`. */
export function deCentavos(c: bigint): string {
  const negativo = c < 0n;
  const abs = negativo ? -c : c;
  return `${negativo ? '-' : ''}${abs / 100n}.${(abs % 100n).toString().padStart(2, '0')}`;
}
