import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import type { AccesoDiarioApi } from '@/lib/diario';

/** Aviso cuando no se puede abrir la pantalla (sin permiso o error de la API). */
export function SinAcceso({ acceso }: { acceso: { ok: true; datos: AccesoDiarioApi } | { ok: false; mensaje: string } }) {
  if (!acceso.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {acceso.mensaje}
      </p>
    );
  }
  return (
    <p role="alert" className="rounded-md border border-borde bg-white p-4">
      El libro diario, el mayor y el balance los consultan Contaduría, Auditoría y quien tiene el rol de contabilidad.
    </p>
  );
}

/** Filtro de período por la URL (formulario GET). `children`: otros campos (por ejemplo, la cuenta). */
export function FiltroPeriodo({
  desde,
  hasta,
  children,
  boton = 'Ver',
}: {
  desde: string;
  hasta: string;
  children?: React.ReactNode;
  boton?: string;
}) {
  return (
    <form method="get" className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-3 print:hidden">
      {children}
      <div>
        <label htmlFor="f-desde" className="block text-sm font-medium">
          Desde
        </label>
        <CampoFecha id="f-desde" name="desde" defaultValue={desde} required className={CLASE_CAMPO} />
      </div>
      <div>
        <label htmlFor="f-hasta" className="block text-sm font-medium">
          Hasta
        </label>
        <CampoFecha id="f-hasta" name="hasta" defaultValue={hasta} required className={CLASE_CAMPO} />
      </div>
      <button type="submit" className="rounded-md border border-borde bg-white px-4 py-2 text-sm font-medium hover:bg-fondo">
        {boton}
      </button>
    </form>
  );
}

export function Error({ mensaje }: { mensaje: string }) {
  return (
    <p role="alert" className="mt-4 rounded-md border border-borde bg-white p-4 text-error">
      {mensaje}
    </p>
  );
}
