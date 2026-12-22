import type { Metadata } from 'next';

import { llamarApi } from '@/lib/api';
import { nombreOficina } from '@/lib/expedientes';
import { PASOS_OFICINA, type FormaApi, type NumeracionApi } from '@/lib/gasto';

import { oficinas } from '../../compras/datos';
import { AgregarForma, EditarForma, EditarNumero, EditarOficinas } from '../Ajustes';
import { accesoGasto } from '../datos';

export const metadata: Metadata = { title: 'Configuración del gasto' };

export default async function Configuracion() {
  const resultado = await accesoGasto();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;
  if (!(acceso.configura || acceso.es_contaduria || acceso.es_auditoria || acceso.es_compras)) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        La configuración la ven Contaduría, Auditoría, Compras y los administradores.
      </p>
    );
  }
  const [todas, formas, numeracion] = await Promise.all([
    oficinas(),
    llamarApi<FormaApi[]>('/api/v1/gasto/formas').catch(() => []),
    llamarApi<NumeracionApi>(`/api/v1/gasto/numeracion?anio=${acceso.anio}`).catch(() => null),
  ]);
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-numeros" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-numeros" className="font-semibold">
          Numeración {acceso.anio}
        </h2>
        <p className="mt-1 text-sm text-suave">
          Contaduría y Auditoría pueden seguir la numeración que usan hoy (por ejemplo, la preventiva 3007 o el
          compromiso 3300).
        </p>
        {numeracion ? (
          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
            <div className="flex items-center justify-between gap-2 rounded-md border border-borde p-3">
              <div>
                <dt className="text-suave">Próxima preventiva</dt>
                <dd className="text-lg font-medium">n.º {numeracion.preventiva}</dd>
              </div>
              {(acceso.es_contaduria || acceso.configura) && (
                <EditarNumero tipo="preventiva" anio={acceso.anio} proximo={numeracion.preventiva} />
              )}
            </div>
            <div className="flex items-center justify-between gap-2 rounded-md border border-borde p-3">
              <div>
                <dt className="text-suave">Próxima intervención de Auditoría</dt>
                <dd className="text-lg font-medium">n.º {numeracion.intervencion}</dd>
              </div>
              {(acceso.es_auditoria || acceso.configura) && (
                <EditarNumero tipo="intervencion" anio={acceso.anio} proximo={numeracion.intervencion} />
              )}
            </div>
            <div className="flex items-center justify-between gap-2 rounded-md border border-borde p-3">
              <div>
                <dt className="text-suave">Próximo compromiso de gastos</dt>
                <dd className="text-lg font-medium">n.º {numeracion.compromiso}</dd>
              </div>
              {(acceso.es_contaduria || acceso.configura) && (
                <EditarNumero tipo="compromiso" anio={acceso.anio} proximo={numeracion.compromiso} />
              )}
            </div>
            <div className="flex items-center justify-between gap-2 rounded-md border border-borde p-3">
              <div>
                <dt className="text-suave">Próxima orden de compra</dt>
                <dd className="text-lg font-medium">n.º {numeracion.orden_compra}</dd>
              </div>
              {(acceso.es_compras || acceso.configura) && (
                <EditarNumero tipo="orden_compra" anio={acceso.anio} proximo={numeracion.orden_compra} />
              )}
            </div>
          </dl>
        ) : (
          <p role="alert" className="mt-3 text-sm text-error">
            No pudimos cargar la numeración.
          </p>
        )}
      </section>

      <section aria-labelledby="t-oficinas" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="t-oficinas" className="font-semibold">
            Qué oficina hace cada paso
          </h2>
          {acceso.configura && <EditarOficinas acceso={acceso} oficinas={todas} />}
        </div>
        <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
          {PASOS_OFICINA.map((p) => (
            <div key={p.campo}>
              <dt className="text-suave">{p.etiqueta}</dt>
              <dd>{nombreOficina(todas, String(acceso[p.campo]))}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="t-formas" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="t-formas" className="font-semibold">
            Formas de contratación
          </h2>
          {acceso.configura && <AgregarForma />}
        </div>
        <p className="mt-1 text-sm text-suave">
          Arranca con «Compra Directa General», la del expediente 8192-D-2026. Las demás las agrega un administrador
          según la normativa del municipio.
        </p>
        <ul className="mt-3 divide-y divide-borde rounded-md border border-borde">
          {formas.map((f) => (
            <li key={f.id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
              <span>
                {f.nombre}
                {!f.activa && <span className="ml-2 text-xs text-suave">(dada de baja)</span>}
              </span>
              {acceso.configura && <EditarForma forma={f} />}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
