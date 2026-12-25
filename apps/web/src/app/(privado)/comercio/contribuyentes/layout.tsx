import { ProveedorMapa } from '@/components/Mapa';
import { config } from '@/lib/config';

import { accesoRentas } from '../../rentas/datos';

/** Las mismas fichas que ve Rentas: el registro es uno solo. */
export default async function LayoutRegistro({ children }: { children: React.ReactNode }) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_registro) return null;
  return <ProveedorMapa imagenes={config.mapaImagenes}>{children}</ProveedorMapa>;
}
