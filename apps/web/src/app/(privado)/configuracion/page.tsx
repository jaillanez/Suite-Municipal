import type { Metadata } from 'next';

import { ErrorApi, llamarApi, type DocumentoRequeridoApi, type RubroConfigApi } from '@/lib/api';
import { dolares, porcentajeUsadas, type ConfiguracionAsistenteApi, type ModeloTextoApi } from '@/lib/asistente';
import type { AccesoExpedientesApi, RecorridosApi } from '@/lib/expedientes';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';

import { FormularioAsistente } from './FormularioAsistente';
import { FormularioDocumento } from './FormularioDocumento';
import { FormularioLogo, type LogoApi } from './FormularioLogo';
import { FormularioModelo } from './FormularioModelo';
import { BorrarModeloNota, FormularioModeloNota } from './FormularioModeloNota';
import { FormularioRubro } from './FormularioRubro';

export const metadata: Metadata = { title: 'Configuración' };

export default async function Configuracion() {
  const resultado = await sesionActual();
  if (resultado.tipo !== 'ok') return null;
  const puedeConfigurar = resultado.sesion.permisos.includes('configurar');

  let documentos: DocumentoRequeridoApi[] = [];
  let errorDocumentos: string | null = null;
  try {
    documentos = await llamarApi<DocumentoRequeridoApi[]>('/api/v1/proveedores/documentos-requeridos');
  } catch (e) {
    errorDocumentos = e instanceof ErrorApi ? e.message : 'No pudimos cargar la documentación exigida a proveedores.';
  }

  let rubros: RubroConfigApi[] = [];
  let errorRubros: string | null = null;
  try {
    rubros = await llamarApi<RubroConfigApi[]>('/api/v1/proveedores/rubros');
  } catch (e) {
    errorRubros = e instanceof ErrorApi ? e.message : 'No pudimos cargar los rubros de proveedores.';
  }

  // Asistente de IA: solo para administradores.
  let asistente: ConfiguracionAsistenteApi | null = null;
  let oficinas: { codigo: string; nombre: string }[] = [];
  let errorAsistente: string | null = null;
  if (puedeConfigurar) {
    try {
      const [cfg, acceso] = await Promise.all([
        llamarApi<ConfiguracionAsistenteApi>('/api/v1/asistente/configuracion'),
        llamarApi<AccesoExpedientesApi>('/api/v1/expedientes/acceso'),
      ]);
      asistente = cfg;
      oficinas = acceso.oficinas.filter((o) => o.activa);
    } catch (e) {
      errorAsistente = e instanceof ErrorApi ? e.message : 'No pudimos cargar la configuración del asistente.';
    }
  }
  // Modelos de texto (sugerencia en gris al escribir en un expediente): solo administradores.
  let modelos: ModeloTextoApi[] = [];
  let errorModelos: string | null = null;
  if (puedeConfigurar) {
    try {
      modelos = await llamarApi<ModeloTextoApi[]>('/api/v1/asistente/modelos');
    } catch (e) {
      errorModelos = e instanceof ErrorApi ? e.message : 'No pudimos cargar los modelos de texto.';
    }
  }
  // Logos del membrete de las notas que se bajan en PDF o Word.
  let logos: LogoApi[] = [];
  if (puedeConfigurar) {
    logos = await llamarApi<LogoApi[]>('/api/v1/expedientes-config/membrete').catch(() => [] as LogoApi[]);
  }
  // Tipos de trámite, para decir cuándo se sugiere cada modelo de nota.
  let tipos: { codigo: string; nombre: string }[] = [];
  if (puedeConfigurar) {
    tipos = await llamarApi<RecorridosApi>('/api/v1/expedientes-config/recorridos')
      .then((r) => r.flujos.map((f) => f.tipo).filter((t) => t.activo))
      .catch(() => []);
  }
  const usadas = asistente ? porcentajeUsadas(asistente.uso_del_mes) : null;
  const nombreDe = (lista: { codigo: string; nombre: string }[], codigo: string) =>
    lista.find((x) => x.codigo === codigo)?.nombre ?? codigo;
  const cuandoSeSugiere = (m: ModeloTextoApi) =>
    [
      m.inicio ? 'nota de inicio' : '',
      m.tipo_codigo ? `trámite ${nombreDe(tipos, m.tipo_codigo)}` : '',
      m.oficina_codigo ? nombreDe(oficinas, m.oficina_codigo) : '',
      m.palabras ? `asunto con: ${m.palabras}` : '',
    ]
      .filter(Boolean)
      .join(' · ');

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-2xl font-semibold">Configuración</h1>
      <p className="mt-1 text-suave">
        Listas que usa el sistema.{' '}
        {puedeConfigurar
          ? 'Cada cambio queda registrado con tu usuario y la fecha.'
          : 'Solo los administradores pueden modificarlas.'}
      </p>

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
            Todavía no se cargó ningún rubro.
            {puedeConfigurar ? ' Usá «Agregar rubro» para armar la lista.' : ''}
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

      {puedeConfigurar && (
        <section aria-labelledby="t-modelos" className="mt-6 rounded-lg border border-borde bg-white">
          <div className="border-b border-borde px-4 py-3">
            <h2 id="t-modelos" className="font-semibold">
              Textos sugeridos del expediente
            </h2>
            <p className="text-sm text-suave">
              Al agregar una actuación o dar un pase, el texto aparece en gris y se usa con Tab (o con el botón «Usar el
              texto sugerido»). Funciona sin IA. Los textos de entrada son borradores: revisalos con los modelos reales
              del municipio.
            </p>
          </div>
          {errorModelos ? (
            <p role="alert" className="px-4 py-4 text-error">
              {errorModelos}
            </p>
          ) : (
            <ul className="divide-y divide-borde">
              {modelos
                .filter((m) => m.uso !== 'nota')
                .map((m) => (
                  <li
                    key={m.clave}
                    className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-start sm:justify-between"
                  >
                    <div className="min-w-0">
                      <p className="font-medium">{m.titulo}</p>
                      <p className="mt-1 text-sm whitespace-pre-line text-suave">{m.texto || 'Sin texto sugerido.'}</p>
                      <p className="mt-1 text-xs text-suave">Última modificación por {m.actualizado_por}</p>
                    </div>
                    <FormularioModelo modelo={m} />
                  </li>
                ))}
            </ul>
          )}
        </section>
      )}

      {puedeConfigurar && logos.length > 0 && (
        <section aria-labelledby="t-membrete" className="mt-6 rounded-lg border border-borde bg-white">
          <div className="border-b border-borde px-4 py-3">
            <h2 id="t-membrete" className="font-semibold">
              Membrete de las notas
            </h2>
            <p className="text-sm text-suave">
              Los logos que van arriba en cada nota al bajarla en PDF o Word, como en los papeles de hoy: las notas con
              el logo de la gestión y los decretos con el escudo. Cuando cambie la gestión, se reemplazan acá.
            </p>
          </div>
          <ul className="divide-y divide-borde">
            {logos.map((l) => (
              <FormularioLogo key={l.clave} logo={l} version={l.actualizado_en ?? ''} />
            ))}
          </ul>
        </section>
      )}

      {puedeConfigurar && !errorModelos && (
        <section aria-labelledby="t-modelos-nota" className="mt-6 rounded-lg border border-borde bg-white">
          <div className="flex flex-col gap-2 border-b border-borde px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 id="t-modelos-nota" className="font-semibold">
                Modelos de nota
              </h2>
              <p className="text-sm text-suave">
                Al escribir una actuación se eligen de la lista «Usar un modelo». Los primeros salieron del expediente
                4121-T-2026 (eximición de tasas), sin datos de personas.
              </p>
            </div>
            <FormularioModeloNota tipos={tipos} oficinas={oficinas} />
          </div>
          <ul className="divide-y divide-borde">
            {modelos
              .filter((m) => m.uso === 'nota')
              .map((m) => (
                <li
                  key={m.clave}
                  className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-start sm:justify-between"
                >
                  <div className="min-w-0">
                    <p className="font-medium">{m.titulo}</p>
                    <p className="mt-1 line-clamp-2 text-sm text-suave">{m.texto}</p>
                    {cuandoSeSugiere(m) && (
                      <p className="mt-1 text-xs text-marca-700">Se sugiere solo: {cuandoSeSugiere(m)}</p>
                    )}
                    <p className="mt-1 text-xs text-suave">Última modificación por {m.actualizado_por}</p>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <FormularioModeloNota modelo={m} tipos={tipos} oficinas={oficinas} />
                    <BorrarModeloNota modelo={m} />
                  </div>
                </li>
              ))}
          </ul>
        </section>
      )}

      {puedeConfigurar && (
        <section aria-labelledby="t-asistente" className="mt-6 rounded-lg border border-borde bg-white">
          <div className="border-b border-borde px-4 py-3">
            <h2 id="t-asistente" className="font-semibold">
              Asistente de IA de expedientes
            </h2>
            <p className="text-sm text-suave">
              Resume expedientes y redacta borradores de actuaciones y pases. La persona revisa y confirma; nada se
              guarda solo.
            </p>
          </div>
          {errorAsistente || !asistente ? (
            <p role="alert" className="px-4 py-4 text-error">
              {errorAsistente ?? 'No pudimos cargar la configuración del asistente.'}
            </p>
          ) : (
            <>
              <div className="space-y-2 border-b border-borde px-4 py-3 text-sm">
                {!asistente.servicio_configurado && (
                  <p role="alert" className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">
                    Falta configurar el servicio de IA en el servidor (variable MUNICIPAL_IA_API_KEY). Hasta entonces el
                    asistente no responde aunque esté encendido.
                  </p>
                )}
                <p>
                  Este mes: <strong>{dolares(asistente.uso_del_mes.gastado_usd)}</strong> de{' '}
                  {dolares(asistente.tope_mensual_usd)} · {asistente.uso_del_mes.pedidos} pedidos ·{' '}
                  {asistente.uso_del_mes.aceptadas} borradores usados tal cual, {asistente.uso_del_mes.editadas} con
                  cambios, {asistente.uso_del_mes.descartadas} descartados
                  {usadas !== null && <> ({usadas} % usados)</>}.
                </p>
                <p className="text-xs text-suave">
                  Modelo: {asistente.modelo}. Última modificación por {asistente.actualizado_por}. Cada pedido queda
                  registrado en la auditoría.
                </p>
              </div>
              <FormularioAsistente cfg={asistente} oficinas={oficinas} />
            </>
          )}
        </section>
      )}
    </div>
  );
}
