import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/lib/clases';

import { CAJA } from '../../rentas/contribuyentes/Listas';

/** Desde y hasta, en la dirección de la página para poder volver. */
export function FiltroFechas({ desde, hasta, children }: { desde: string; hasta: string; children?: React.ReactNode }) {
  return (
    <form className={`${CAJA} grid grid-cols-2 items-end gap-3 sm:flex sm:flex-wrap`}>
      <div>
        <label htmlFor="r-desde" className="text-sm font-medium">
          Desde
        </label>
        <CampoFecha id="r-desde" name="desde" required defaultValue={desde} className={CLASE_CAMPO} />
      </div>
      <div>
        <label htmlFor="r-hasta" className="text-sm font-medium">
          Hasta
        </label>
        <CampoFecha id="r-hasta" name="hasta" required defaultValue={hasta} className={CLASE_CAMPO} />
      </div>
      {children}
      <button type="submit" className={CLASE_BOTON_PRINCIPAL}>
        Ver
      </button>
    </form>
  );
}
