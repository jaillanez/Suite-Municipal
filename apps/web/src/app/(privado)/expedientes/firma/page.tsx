import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import type { ClaveFirmaApi } from '@/lib/expedientes';

import { accesoExpedientes } from '../datos';
import { Blanquear, ClaveFirma, FirmaObligatoria } from './Formularios';

export const metadata: Metadata = { title: 'Mi clave de firma' };

/** Firma electrónica: cada persona crea su clave de firma; Mesa de Entradas decide si es
 * obligatoria y borra la de quien la olvidó. */
export default async function Firma() {
  const resultado = await accesoExpedientes();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;
  const { firma } = acceso;
  let claves: ClaveFirmaApi[] = [];
  let error: string | null = null;
  if (acceso.gestiona) {
    try {
      claves = await llamarApi<ClaveFirmaApi[]>('/api/v1/expedientes-config/claves-firma');
    } catch (e) {
      error = e instanceof ErrorApi ? e.message : 'No pudimos cargar las claves de firma.';
    }
  }
  return (
    <div className="space-y-6">
      <section aria-labelledby="t-mi-firma" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-mi-firma" className="font-semibold">
          Mi clave de firma
        </h2>
        <p className="mt-1 text-sm text-suave">
          Con tu clave de firma, cada actuación, pase o devolución queda <strong>firmada electrónicamente</strong> a tu
          nombre. Es firma electrónica (Ley 25.506): no reemplaza a la firma digital con certificado.
        </p>
        <p className="mt-3 text-sm">
          {firma.tiene_clave ? 'Ya tenés tu clave de firma.' : 'Todavía no creaste tu clave de firma.'}{' '}
          {firma.obligatoria ? 'En este municipio la firma es obligatoria.' : 'Por ahora la firma es opcional.'}
        </p>
        {firma.bloqueada_hasta && (
          <p role="alert" className="mt-2 text-sm text-error">
            Tu clave está bloqueada por intentos fallidos hasta el {fechaHora(firma.bloqueada_hasta)}.
          </p>
        )}
        <div className="mt-3">
          <ClaveFirma tiene={firma.tiene_clave} />
        </div>
        <p className="mt-3 text-xs text-suave">
          Si la olvidás, pedile a Mesa de Entradas que la borre y creá una nueva.
        </p>
      </section>

      {acceso.gestiona && (
        <section aria-labelledby="t-firmas" className="rounded-lg border border-borde bg-white p-4">
          <h2 id="t-firmas" className="font-semibold">
            Firma en el municipio (Mesa de Entradas)
          </h2>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <p className="text-sm">
              Firma: <strong>{firma.obligatoria ? 'obligatoria' : 'opcional'}</strong>
            </p>
            <FirmaObligatoria obligatoria={firma.obligatoria} />
          </div>
          {error ? (
            <p role="alert" className="mt-3 text-sm text-error">
              {error}
            </p>
          ) : claves.length === 0 ? (
            <p className="mt-3 text-sm text-suave">Nadie creó su clave de firma todavía.</p>
          ) : (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-sm">
                <caption className="sr-only">Personas con clave de firma</caption>
                <thead>
                  <tr className="text-left text-suave">
                    <th className="py-2 pr-3 font-medium">Persona</th>
                    <th className="py-2 pr-3 font-medium">Correo</th>
                    <th className="py-2 pr-3 font-medium">Creada o cambiada</th>
                    <th className="py-2 font-medium">
                      <span className="sr-only">Acciones</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {claves.map((k) => (
                    <tr key={k.actor_id} className="border-t border-borde">
                      <td className="py-2 pr-3">
                        {k.nombre}
                        {k.bloqueada_hasta && <span className="ml-2 text-xs text-error">(bloqueada)</span>}
                      </td>
                      <td className="py-2 pr-3">{k.email}</td>
                      <td className="py-2 pr-3">{fechaHora(k.actualizado_en)}</td>
                      <td className="py-2 text-right">
                        <Blanquear actor={k.actor_id} nombre={k.nombre} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
