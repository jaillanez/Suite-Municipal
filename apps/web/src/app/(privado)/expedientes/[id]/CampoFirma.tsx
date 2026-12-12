import Link from 'next/link';

import { CampoClave } from '@/components/CampoClave';
import type { FirmaApi } from '@/lib/expedientes';

/** Clave de firma dentro de cada acción del expediente. Con la clave, la actuación queda firmada
 * electrónicamente a nombre de quien la escribe. Si la firma es obligatoria, no se puede omitir. */
export function CampoFirma({ firma, id }: { firma?: FirmaApi; id: string }) {
  if (!firma) return null;
  if (!firma.tiene_clave) {
    return firma.obligatoria ? (
      <p role="note" className="mt-4 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
        Las actuaciones se firman y todavía no creaste tu clave de firma.{' '}
        <Link href="/expedientes/firma" className="underline">
          Crear mi clave de firma
        </Link>
      </p>
    ) : null;
  }
  return (
    <>
      <label htmlFor={id} className="mt-4 block text-sm font-medium">
        Clave de firma
        {!firma.obligatoria && <span className="font-normal text-suave"> (opcional)</span>}
      </label>
      <CampoClave id={id} name="clave_firma" required={firma.obligatoria} />
      <p className="mt-1 text-xs text-suave">
        {firma.obligatoria
          ? 'Queda firmada electrónicamente a tu nombre.'
          : 'Si la escribís, queda firmada electrónicamente a tu nombre.'}
      </p>
    </>
  );
}
