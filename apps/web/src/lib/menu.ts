export interface ItemMenu {
  ruta: string;
  etiqueta: string;
  icono: 'inicio' | 'proveedores' | 'contabilidad' | 'configuracion';
  permiso: string;
}

/** Secciones del área privada. Solo se listan las que funcionan. */
export const MENU: ItemMenu[] = [
  { ruta: '/inicio', etiqueta: 'Inicio', icono: 'inicio', permiso: 'ingresar' },
  { ruta: '/registro-proveedores', etiqueta: 'Proveedores', icono: 'proveedores', permiso: 'revisar_proveedores' },
  { ruta: '/contabilidad', etiqueta: 'Contabilidad', icono: 'contabilidad', permiso: 'ingresar' },
  { ruta: '/configuracion', etiqueta: 'Configuración', icono: 'configuracion', permiso: 'ingresar' },
];

export function menuPara(permisos: string[]): ItemMenu[] {
  return MENU.filter((item) => permisos.includes(item.permiso));
}
