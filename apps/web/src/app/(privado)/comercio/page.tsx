import { redirect } from 'next/navigation';

import { accesoHabilitaciones } from '../habilitaciones/datos';
import { accesoRentas } from '../rentas/datos';

/** Abre en la primera sección que ve la persona. */
export default async function Comercio() {
  const [registro, habilitaciones] = await Promise.all([accesoRentas(), accesoHabilitaciones()]);
  if (habilitaciones.ok && habilitaciones.datos.ve) redirect('/comercio/resumen');
  if (registro.ok && registro.datos.ve_registro) redirect('/comercio/propietarios');
  return null;
}
