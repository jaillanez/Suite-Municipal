/** Tipos de la API de compras y funciones puras (se prueban sin servidor). */

export type EstadoPedido = 'borrador' | 'confirmado' | 'adjudicado';

export const ESTADOS_PEDIDO: { valor: EstadoPedido | ''; etiqueta: string }[] = [
  { valor: '', etiqueta: 'Todos' },
  { valor: 'borrador', etiqueta: 'En preparación' },
  { valor: 'confirmado', etiqueta: 'En cotización' },
  { valor: 'adjudicado', etiqueta: 'Adjudicados' },
];

export interface AccesoComprasApi {
  participa: boolean;
  oficina_compras: string;
  es_compras: boolean;
  configura: boolean;
  max_presupuestos: number;
}

export interface ArticuloApi {
  id: string;
  codigo: string;
  descripcion: string;
  unidad: string;
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface ProveedorBreveApi {
  id: string;
  razon_social: string;
  nombre_fantasia: string;
  cuit: string;
}

export interface PedidoResumenApi {
  id: string;
  numero: number;
  anio: number;
  expediente_id: string;
  expediente: string;
  asunto: string;
  oficina_solicitante: string;
  oficina_destino: string;
  expediente_en: string;
  fecha: string;
  estado: EstadoPedido;
  estado_etiqueta: string;
  actualizado_en: string;
}

export interface ItemPedidoApi {
  id: string;
  orden: number;
  descripcion: string;
  cantidad: string;
  unidad: string;
  articulo: ArticuloApi | null;
  menor_precio: string | null;
  importe_menor: string | null;
  con_menor_precio: string[];
  adjudicado_a: string | null;
  importe_adjudicado: string | null;
  motivo_adjudicacion: string;
}

export interface PresupuestoApi {
  id: string;
  columna: number;
  proveedor_id: string;
  proveedor_nombre: string;
  fecha: string;
  cargado_por: string;
  precios: Record<string, string>;
  total_cotizado: string;
  total_adjudicado: string;
}

export interface PedidoApi {
  id: string;
  numero: number;
  anio: number;
  fecha: string;
  expediente_id: string;
  expediente: string;
  asunto: string;
  expediente_en: string;
  oficina_solicitante: string;
  oficina_destino: string;
  observaciones: string;
  estado: EstadoPedido;
  estado_etiqueta: string;
  creado_por: string;
  confirmado_por: string | null;
  confirmado_en: string | null;
  adjudicado_por: string | null;
  adjudicado_en: string | null;
  items: ItemPedidoApi[];
  presupuestos: PresupuestoApi[];
  total_menor_precio: string;
  total_adjudicado: string;
  acciones: { editar: boolean; confirmar: boolean; cotizar: boolean; adjudicar: boolean; reabrir: boolean };
}

function miles(entero: string): string {
  return entero.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

/** `"50.000"` → `50`; `"2.500"` → `2,5`; `"1500.000"` → `1.500`. Sin cuentas en coma flotante. */
export function cantidadLegible(valor: string): string {
  const [entero = '0', dec = ''] = valor.trim().split('.');
  const decimales = dec.replace(/0+$/, '');
  return decimales ? `${miles(entero)},${decimales}` : miles(entero);
}

/** Precio unitario con 2 a 4 decimales: `"1772.0000"` → `$ 1.772,00`; `"38532.2596"` → `$ 38.532,2596`. */
export function precioLegible(valor: string | null | undefined): string {
  if (!valor) return '';
  const [entero = '0', dec = ''] = valor.trim().split('.');
  const decimales = `${dec}00`.slice(0, Math.max(2, dec.replace(/0+$/, '').length));
  return `$ ${miles(entero)},${decimales}`;
}

/** `"1772.0000"` → `1772,00` (o con los decimales que tenga), para precargar un campo. */
export function precioParaCampo(valor: string | undefined): string {
  if (!valor) return '';
  return precioLegible(valor).replace('$ ', '').replace(/\./g, '');
}

/** Columna del presupuesto: «Pres. 1». */
export function columna(n: number): string {
  return `Pres. ${n}`;
}

/** Ítems adjudicados por presupuesto, en el orden de las columnas (el pie del cuadro). */
export function adjudicadosPorPresupuesto(pedido: PedidoApi): { presupuesto: PresupuestoApi; items: number }[] {
  return pedido.presupuestos
    .map((p) => ({ presupuesto: p, items: pedido.items.filter((i) => i.adjudicado_a === p.id).length }))
    .filter((x) => x.items > 0);
}

const COLOR_ESTADO: Record<EstadoPedido, string> = {
  borrador: 'bg-fondo text-suave',
  confirmado: 'bg-amber-50 text-amber-900',
  adjudicado: 'bg-green-50 text-exito',
};

export function claseEstadoPedido(estado: EstadoPedido): string {
  return `rounded px-2 py-0.5 text-xs font-medium ${COLOR_ESTADO[estado] ?? 'bg-fondo'}`;
}
