export interface ItemMenu {
  ruta: string;
  etiqueta: string;
  /** Otras rutas que son parte de la misma sección. */
  tambien?: string[];
  icono: 'inicio' | 'expedientes' | 'compras' | 'gasto' | 'tesoreria' | 'proveedores' | 'contabilidad' | 'presupuesto' | 'flota' | 'comercio' | 'rentas' | 'antenas' | 'configuracion';
  permiso: string;
  /** También la ve quien tiene este, aunque no tenga el otro. */
  otroPermiso?: string;
}

/** Secciones del área privada. Solo se listan las que funcionan. */
export const MENU: ItemMenu[] = [
  { ruta: '/inicio', etiqueta: 'Inicio', icono: 'inicio', permiso: 'ingresar' },
  // Lo ven todos: adentro se explica si la persona no integra ninguna oficina.
  { ruta: '/expedientes', etiqueta: 'Expedientes', icono: 'expedientes', permiso: 'ingresar' },
  // Lo ven todos: los pedidos se arman desde el expediente de cada oficina.
  { ruta: '/compras', etiqueta: 'Compras', icono: 'compras', permiso: 'ingresar' },
  // Preventiva, intervenciones y decreto: cada oficina actúa desde el pedido de compra.
  { ruta: '/gasto', etiqueta: 'Gasto', icono: 'gasto', permiso: 'ingresar' },
  // Órdenes de pago, pagos y retenciones: cada oficina actúa desde el pedido de compra.
  { ruta: '/tesoreria', etiqueta: 'Tesorería', icono: 'tesoreria', permiso: 'ingresar' },
  { ruta: '/registro-proveedores', etiqueta: 'Proveedores', icono: 'proveedores', permiso: 'revisar_proveedores' },
  { ruta: '/contabilidad', etiqueta: 'Contabilidad', icono: 'contabilidad', permiso: 'ingresar' },
  // Lo ven todos: adentro se explica si la persona no participa (Hacienda habilita a cada sector).
  { ruta: '/presupuesto', etiqueta: 'Presupuesto', icono: 'presupuesto', permiso: 'ingresar' },
  // Lo ven todos: adentro se explica si la persona no integra la oficina de Flota (o una de consulta).
  { ruta: '/flota', etiqueta: 'Flota', icono: 'flota', permiso: 'ingresar' },
  // Lo ven todos: adentro se explica si la persona no integra la oficina de Rentas (o una de consulta).
  { ruta: '/rentas', etiqueta: 'Rentas', icono: 'rentas', permiso: 'ingresar' },
  // Otra oficina, con el mismo registro de contribuyentes que Rentas. Habilitaciones es una de sus secciones.
  { ruta: '/comercio', tambien: ['/habilitaciones'], etiqueta: 'Comercio', icono: 'comercio', permiso: 'ingresar' },
  // También entra la empresa de afuera que las inspecciona: es lo único que ve.
  { ruta: '/antenas', etiqueta: 'Antenas', icono: 'antenas', permiso: 'ingresar', otroPermiso: 'operar_antenas' },
  { ruta: '/configuracion', etiqueta: 'Configuración', icono: 'configuracion', permiso: 'ingresar' },
];

export function menuPara(permisos: string[]): ItemMenu[] {
  return MENU.filter((item) => permisos.includes(item.permiso) || (!!item.otroPermiso && permisos.includes(item.otroPermiso)));
}
