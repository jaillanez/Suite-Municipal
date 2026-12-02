import type { Metadata } from 'next';

import { ErrorApi, llamarApi, type ParametroApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';

import { EditarParametro } from './EditarParametro';

export const metadata: Metadata = { title: 'Configuración' };

export default async function Configuracion() {
  const resultado = await sesionActual();
  if (resultado.tipo !== 'ok') return null;
  const puedeConfigurar = resultado.sesion.permisos.includes('configurar');

  let parametros: ParametroApi[] = [];
  let error: string | null = null;
  try {
    parametros = await llamarApi<ParametroApi[]>('/api/v1/configuracion/parametros');
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar la configuración.';
  }

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-2xl font-semibold">Configuración</h1>
      <p className="mt-1 text-suave">
        Datos generales del sistema.{' '}
        {puedeConfigurar
          ? 'Cada cambio queda registrado con tu usuario, la fecha y el valor anterior.'
          : 'Solo los administradores pueden modificarlos.'}
      </p>

      {error ? (
        <p role="alert" className="mt-6 rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : (
        <section aria-labelledby="t-municipio" className="mt-6 rounded-lg border border-borde bg-white">
          <h2 id="t-municipio" className="border-b border-borde px-4 py-3 font-semibold">
            Municipio
          </h2>
          <ul className="divide-y divide-borde">
            {parametros.map((p) => (
              <li key={p.clave} className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <p className="text-sm text-suave">{p.etiqueta}</p>
                  <p className="font-medium">{p.valor}</p>
                  <p className="mt-1 text-xs text-suave">
                    Última modificación: {fechaHora(p.actualizado_en)} por {p.actualizado_por}
                  </p>
                </div>
                {puedeConfigurar && (
                  <EditarParametro
                    clave={p.clave}
                    etiqueta={p.etiqueta}
                    ayuda={p.ayuda}
                    valor={p.valor}
                    largoMaximo={p.largo_maximo}
                  />
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
