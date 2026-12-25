import { ProveedorMapa } from '@/components/Mapa';
import { config } from '@/lib/config';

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
    <ProveedorMapa imagenes={config.mapaImagenes}>
      <div className="space-y-5">
        <Secciones />
        {children}
      </div>
    </ProveedorMapa>
  );
}
