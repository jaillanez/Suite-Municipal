/** Tipos de la API de contabilidad (plan de cuentas y clasificadores presupuestarios). */

export interface SectorApi {
  codigo: string;
  nombre: string;
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface ObjetoGastoApi {
  prefijo: string;
  prefijo_formateado: string;
  nombre: string;
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface PartidaApi {
  codigo: string;
  codigo_formateado: string;
  descripcion: string;
  tipo: 'gasto' | 'recurso';
  tipo_etiqueta: string;
  objeto_prefijo: string | null;
  asignacion: 'directa' | 'compartida' | null;
  asignacion_etiqueta: string;
  sector_codigo: string | null;
  sector_pendiente: boolean;
  activo: boolean;
  origen: string;
  actualizado_en: string;
  actualizado_por: string;
}

export interface CuentaApi {
  id: string;
  codigo: string;
  nombre: string;
  padre_id: string | null;
  nivel: number;
  imputable: boolean;
  activo: boolean;
  tiene_hijas: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface ImportacionApi {
  cuentas: number;
  errores: string[];
  importado: boolean;
}

export interface EstadoAccion {
  ok: boolean;
  mensaje: string;
}

/** Cuentas que pueden tener cuentas debajo: activas y no imputables. */
export function cuentasSuperiores(cuentas: CuentaApi[]): CuentaApi[] {
  return cuentas.filter((c) => c.activo && !c.imputable);
}
