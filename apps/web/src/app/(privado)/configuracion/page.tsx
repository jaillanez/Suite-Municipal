import type { Metadata } from 'next';

import { ErrorApi, llamarApi, type DocumentoRequeridoApi, type ParametroApi, type RubroConfigApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';

import { EditarParametro } from './EditarParametro';
import { FormularioDocumento } from './FormularioDocumento';
import { FormularioRubro } from './FormularioRubro';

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

  let documentos: DocumentoRequeridoApi[] = [];
  let errorDocumentos: string | null = null;
  try {
    documentos = await llamarApi<DocumentoRequeridoApi[]>('/api/v1/proveedores/documentos-requeridos');
  } catch (e) {
    errorDocumentos =
      e instanceof ErrorApi ? e.message : 'No pudimos cargar la documentación exigida a proveedores.';
  }

  let rubros: RubroConfigApi[] = [];
  let errorRubros: string | null = null;
  try {
    rubros = await llamarApi<RubroConfigApi[]>('/api/v1/proveedores/rubros');
  } catch (e) {
    errorRubros = e instanceof ErrorApi ? e.message : 'No pudimos cargar los rubros de proveedores.';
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

      <section aria-labelledby="t-documentos" className="mt-6 rounded-lg border border-borde bg-white">
        <div className="flex flex-col gap-3 border-b border-borde px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 id="t-documentos" className="font-semibold">
              Documentación exigida a proveedores
            </h2>
            <p className="text-sm text-suave">
              Lo que el proveedor tiene que presentar para inscribirse en el registro.
            </p>
          </div>
          {puedeConfigurar && !errorDocumentos && <FormularioDocumento />}
        </div>
        {errorDocumentos ? (
          <p role="alert" className="px-4 py-4 text-error">
            {errorDocumentos}
          </p>
        ) : documentos.length === 0 ? (
          <p className="px-4 py-4 text-suave">
            Todavía no se cargó ningún documento.
            {puedeConfigurar ? ' Usá «Agregar documento» para armar la lista.' : ''}
          </p>
        ) : (
          <ul className="divide-y divide-borde">
            {documentos.map((d) => (
              <li key={d.id} className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <p className={`font-medium ${d.activo ? '' : 'text-suave line-through'}`}>{d.nombre}</p>
                  {d.descripcion && <p className="mt-1 text-sm text-suave">{d.descripcion}</p>}
                  <p className="mt-1 flex flex-wrap gap-2 text-xs">
                    <span className="rounded bg-fondo px-2 py-0.5">{d.obligatorio ? 'Obligatorio' : 'Opcional'}</span>
                    {d.exige_vencimiento && <span className="rounded bg-fondo px-2 py-0.5">Con vencimiento</span>}
                    {!d.activo && <span className="rounded bg-fondo px-2 py-0.5">Ya no se pide</span>}
                  </p>
                  <p className="mt-1 text-xs text-suave">
                    Última modificación: {fechaHora(d.actualizado_en)} por {d.actualizado_por}
                  </p>
                </div>
                {puedeConfigurar && <FormularioDocumento documento={d} />}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="t-rubros" className="mt-6 rounded-lg border border-borde bg-white">
        <div className="flex flex-col gap-3 border-b border-borde px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 id="t-rubros" className="font-semibold">
              Rubros de proveedores
            </h2>
            <p className="text-sm text-suave">
              Lo que el proveedor puede elegir al inscribirse. Sin rubros cargados, el formulario público no se abre.
            </p>
          </div>
          {puedeConfigurar && !errorRubros && <FormularioRubro />}
        </div>
        {errorRubros ? (
          <p role="alert" className="px-4 py-4 text-error">
            {errorRubros}
          </p>
        ) : rubros.length === 0 ? (
          <p className="px-4 py-4 text-suave">
            Todavía no se cargó ningún rubro.{puedeConfigurar ? ' Usá «Agregar rubro» para armar la lista.' : ''}
          </p>
        ) : (
          <ul className="divide-y divide-borde">
            {rubros.map((r) => (
              <li key={r.id} className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className={`font-medium ${r.activo ? '' : 'text-suave line-through'}`}>{r.nombre}</p>
                  <p className="text-xs text-suave">
                    {r.activo ? '' : 'Ya no se ofrece · '}Última modificación: {fechaHora(r.actualizado_en)} por{' '}
                    {r.actualizado_por}
                  </p>
                </div>
                {puedeConfigurar && <FormularioRubro rubro={r} />}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
