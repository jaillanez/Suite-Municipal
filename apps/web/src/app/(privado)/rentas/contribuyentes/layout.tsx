import { accesoRentas } from '../datos';
import { Secciones } from './Secciones';

export default async function LayoutContribuyentes({ children }: { children: React.ReactNode }) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve) return null;
  if (!acceso.datos.ve_contribuyentes) {
    return (
      <p className="rounded-md border border-borde bg-white p-4 text-sm">
        Los contribuyentes los consultan Rentas y las oficinas de consulta que elija un administrador en Configuración.
      </p>
    );
  }
  return (
    <div className="space-y-5">
      <p className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
        Son copias de informes del sistema actual de Rentas, cada una con su fecha. Sirven para consultar: no para cobrar
        ni para certificar si hay deuda.
      </p>
      <Secciones />
      {children}
    </div>
  );
}
