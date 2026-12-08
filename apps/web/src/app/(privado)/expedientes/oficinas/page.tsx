import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import { nombreOficina, type IntegranteApi, type NumeracionApi, type OficinaApi } from '@/lib/expedientes';

import { accesoExpedientes } from '../datos';
import { EditarIntegrante, EditarNumeracion, EditarOficina, NuevaOficina, NuevoIntegrante } from './Formularios';

export const metadata: Metadata = { title: 'Oficinas e integrantes' };

export default async function Oficinas() {
  const resultado = await accesoExpedientes();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  if (!resultado.acceso.gestiona) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Solo Mesa de Entradas administra las oficinas y quiénes las integran.
      </p>
    );
  }

  let oficinas: OficinaApi[] = [];
  let integrantes: IntegranteApi[] = [];
  let numeracion: NumeracionApi | null = null;
  let error: string | null = null;
  try {
    [oficinas, integrantes, numeracion] = await Promise.all([
      llamarApi<OficinaApi[]>('/api/v1/expedientes-config/oficinas'),
      llamarApi<IntegranteApi[]>('/api/v1/expedientes-config/integrantes'),
      llamarApi<NumeracionApi>('/api/v1/expedientes-config/numeracion'),
    ]);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar las oficinas.';
  }
  if (error) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {error}
      </p>
    );
  }

  return (
    <div className="space-y-8">
      {numeracion && (
        <section aria-labelledby="t-numeracion" className="rounded-lg border border-borde bg-white p-4">
          <h2 id="t-numeracion" className="font-semibold">
            Numeración de expedientes {numeracion.anio}
          </h2>
          <p className="mt-1 text-sm text-suave">
            El sistema da el número al registrar cada carátula: correlativo en el año, empieza en 1 cada 1 de enero y no se
            repite aunque varias personas registren al mismo tiempo.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <p>
              Próximo número: <span className="text-lg font-medium">n.º {numeracion.proximo}</span>
            </p>
            <EditarNumeracion anio={numeracion.anio} proximo={numeracion.proximo} />
          </div>
        </section>
      )}

      <section aria-labelledby="t-oficinas">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 id="t-oficinas" className="font-semibold">
            Oficinas
          </h2>
          <NuevaOficina />
        </div>
        <p className="mb-3 text-sm text-suave">
          La lista inicial sale de las oficinas que intervienen en el expediente de compra 8192-D-2026. Corregila y
          agregá las que falten.
        </p>
        <div className="overflow-x-auto rounded-lg border border-borde bg-white">
          <table className="w-full text-sm">
            <thead className="bg-fondo text-left">
              <tr>
                <th scope="col" className="px-3 py-2">
                  Código
                </th>
                <th scope="col" className="px-3 py-2">
                  Nombre
                </th>
                <th scope="col" className="px-3 py-2">
                  Letra
                </th>
                <th scope="col" className="px-3 py-2">
                  Estado
                </th>
                <th scope="col" className="px-3 py-2">
                  Integrantes
                </th>
                <th scope="col" className="px-3 py-2">
                  <span className="sr-only">Acciones</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-borde">
              {oficinas.map((o) => (
                <tr key={o.codigo}>
                  <td className="px-3 py-2 font-mono">{o.codigo}</td>
                  <td className="px-3 py-2">{o.nombre}</td>
                  <td className="px-3 py-2 font-mono">{o.letra ?? <span className="font-sans text-suave">Sin cargar</span>}</td>
                  <td className="px-3 py-2">{o.activa ? 'Activa' : <span className="text-suave">Inactiva</span>}</td>
                  <td className="px-3 py-2">
                    {integrantes.filter((i) => i.activo && i.oficina_codigo === o.codigo).length}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <EditarOficina oficina={o} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="t-integrantes">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 id="t-integrantes" className="font-semibold">
            Quiénes integran cada oficina
          </h2>
          <NuevoIntegrante oficinas={oficinas} />
        </div>
        <p className="mb-3 text-sm text-suave">
          Se reconoce a cada persona por el correo con el que ingresa. Solo quien integra la oficina que tiene el
          expediente puede agregar actuaciones, dar pase o archivarlo.
        </p>
        {integrantes.length === 0 ? (
          <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">Todavía no hay personas cargadas.</p>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-borde bg-white">
            <table className="w-full text-sm">
              <thead className="bg-fondo text-left">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Nombre
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Correo
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Oficina
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Estado
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Último cambio
                  </th>
                  <th scope="col" className="px-3 py-2">
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {integrantes.map((i) => (
                  <tr key={i.id} className={i.activo ? '' : 'text-suave'}>
                    <td className="px-3 py-2">{i.nombre}</td>
                    <td className="px-3 py-2 break-all">{i.email}</td>
                    <td className="px-3 py-2">{nombreOficina(oficinas, i.oficina_codigo)}</td>
                    <td className="px-3 py-2">{i.activo ? 'Integra' : 'Ya no integra'}</td>
                    <td className="px-3 py-2 text-xs">
                      {fechaHora(i.actualizado_en)} · {i.actualizado_por}
                    </td>
                    <td className="px-3 py-2 text-right">
                      <EditarIntegrante integrante={i} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
