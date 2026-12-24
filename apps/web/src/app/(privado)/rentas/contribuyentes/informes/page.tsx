import type { Metadata } from 'next';

import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { cantidadInforme, ETIQUETA_INFORME, type InformeApi } from '@/lib/rentas';

import { Accion } from '../../../presupuesto/Accion';
import { borrarInforme } from '../../acciones';
import { accesoRentas, leer } from '../../datos';
import { SubirInforme } from './SubirInforme';

export const metadata: Metadata = { title: 'Informes subidos · Rentas' };

export default async function Informes() {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_contribuyentes) return null;
  const { opera, hoy } = acceso.datos;
  const r = await leer<InformeApi[]>('/api/v1/rentas/informes', 'No pudimos cargar los informes.');
  return (
    <section aria-labelledby="t-informes" className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 id="t-informes" className="font-semibold">
            Informes subidos
          </h2>
          <p className="mt-1 text-sm text-suave">
            Los Excel del sistema actual: padrón de contribuyentes, vista completa de la cuenta corriente y estado de planes
            de pago. Si un inmueble o un plan está en varios, se muestra el del informe más nuevo.
          </p>
        </div>
        {opera && <SubirInforme hoy={hoy} />}
      </div>
      {!r.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {r.mensaje}
        </p>
      ) : r.datos.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">Todavía no se subió ninguno.</p>
      ) : (
        <ul className="space-y-3">
          {r.datos.map((x) => (
            <li
              key={x.id}
              className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-borde bg-white p-4"
            >
              <div className="min-w-0 text-sm">
                <p className="text-base font-medium">
                  {ETIQUETA_INFORME[x.tipo]}, al {fechaCalendario(x.fecha)}
                </p>
                {x.detalle && <p>{x.detalle}</p>}
                <p className="text-suave">
                  {cantidadInforme(x.tipo, x.cantidad)}
                  {x.sin_leer > 0 && ` · ${x.sin_leer} sin leer`} · Lo subió {x.subido_por} el {fechaHora(x.subido_en)}
                </p>
              </div>
              {opera && (
                <Accion
                  accion={borrarInforme}
                  ocultos={{ id: x.id }}
                  texto="Borrar"
                  accesible={`${ETIQUETA_INFORME[x.tipo]} al ${fechaCalendario(x.fecha)}`}
                  titulo="Borrar el informe"
                  descripcion={`Se borran de 1908 los datos que trajo (${cantidadInforme(x.tipo, x.cantidad)}). Se puede volver a subir el Excel.`}
                  textoConfirmar="Borrar informe"
                  variante="peligro"
                />
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
