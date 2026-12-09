/** Usuarios de 1908 (Configuración → Usuarios). La contraseña es la de Riva+: acá no se maneja. */

export interface UsuarioApi {
  id: string;
  /** DNI enmascarado, por ejemplo 20.***.456. */
  dni: string;
  nombre: string;
  email: string;
  roles: string[];
  activo: boolean;
  /** Su DNI está en MUNICIPAL_ADMINISTRADORES_DNI: siempre es administrador. */
  administrador_fijo: boolean;
  /** Ya ingresó alguna vez con su usuario de Riva+. */
  ingreso: boolean;
  ultimo_ingreso: string | null;
  actualizado_por: string;
}

export const NOMBRE_ROL: Record<string, string> = {
  administrador: 'Administrador',
  usuario: 'Usuario',
  registro_proveedores: 'Registro de proveedores',
  contabilidad: 'Contabilidad',
  presupuesto: 'Presupuesto (Hacienda)',
  expedientes: 'Expedientes (Mesa de Entradas)',
};

/** Qué habilita cada rol (según la matriz de permisos de la API). */
export const AYUDA_ROL: Record<string, string> = {
  administrador: 'Configuración, usuarios y consulta de todos los expedientes.',
  usuario: 'Entrar al sistema. Lo que hace en cada oficina depende de las oficinas que integra.',
  registro_proveedores: 'Revisar las inscripciones de proveedores.',
  contabilidad: 'Mantener el plan de cuentas y los clasificadores.',
  presupuesto: 'Abrir y cerrar el ejercicio y revisar el presupuesto de todos los sectores.',
  expedientes: 'Registrar carátulas y administrar oficinas e integrantes.',
};

export const ROLES = Object.keys(NOMBRE_ROL);

/** Roles marcados en un formulario, solo los conocidos. */
export function rolesDelFormulario(valores: FormDataEntryValue[]): string[] {
  return [...new Set(valores.map(String).filter((r) => ROLES.includes(r)))].sort();
}
