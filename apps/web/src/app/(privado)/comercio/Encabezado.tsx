import { accesoHabilitaciones } from '../habilitaciones/datos';
import { accesoRentas } from '../rentas/datos';
import { Pestanas } from './Pestanas';

/** El título de la sección y sus pestañas, según lo que ve cada oficina. También está en Habilitaciones. */
export async function Encabezado() {
  const [registro, habilitaciones] = await Promise.all([accesoRentas(), accesoHabilitaciones()]);
  const falla = [registro, habilitaciones].find((a) => !a.ok);
  const ve = {
    registro: registro.ok && registro.datos.ve_registro,
    habilitaciones: habilitaciones.ok && habilitaciones.datos.ve,
  };
  return (
    <div className="print:hidden">
      <h1 className="text-2xl font-semibold">Comercio</h1>
      {falla && !falla.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {falla.mensaje}
        </p>
      ) : (
        (ve.registro || ve.habilitaciones) && <Pestanas ve={ve} />
      )}
    </div>
  );
}
