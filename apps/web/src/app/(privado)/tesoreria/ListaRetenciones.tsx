import Link from 'next/link';

import {
  porcentaje,
  textoVigencia,
  type AccesoTesoreriaApi,
  type ReglaRetencionApi,
  type TipoRetencionApi,
} from '@/lib/tesoreria';

import { FormularioRetencion } from './Ajustes';

function resumenReglas(reglas: ReglaRetencionApi[]): string {
  if (reglas.length === 0) return 'sin reglas';
  if (reglas.length === 1) {
    const r = reglas[0]!;
    return r.modo === 'alicuota' && r.alicuota ? porcentaje(r.alicuota) : r.modo_etiqueta.toLowerCase();
  }
  return `${reglas.length} reglas por concepto y condición`;
}

/** Las retenciones con la versión que vale hoy y el enlace a sus versiones e historial.
 *  Tesorería o un administrador agregan y editan; Contaduría y Auditoría solo miran. */
export function ListaRetenciones({
  tipos,
  acceso,
}: {
  tipos: TipoRetencionApi[] | null;
  acceso: AccesoTesoreriaApi;
}) {
  return (
    <section aria-labelledby="t-retenciones" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="t-retenciones" className="font-semibold">
          Retenciones (IIBB, ARCA y otras)
        </h2>
        {acceso.administra && <FormularioRetencion hoy={acceso.hoy} />}
      </div>
      <p className="mt-1 text-sm text-suave">
        Cada retención tiene versiones con su período de vigencia: cuando cambia la legislación se agrega una versión
        nueva desde la fecha en que rige. Cada versión tiene una regla por concepto y condición del proveedor (alícuota
        o escala, monto no sujeto mensual, mínimo de retención, tope y base). Cada pago usa la versión vigente a la
        fecha del pago y la conserva.
        {!acceso.administra && ' Las cargan Tesorería o un administrador.'}
      </p>
      {tipos === null ? (
        <p role="alert" className="mt-3 text-sm text-error">
          No pudimos cargar las retenciones.
        </p>
      ) : tipos.length === 0 ? (
        <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          Todavía no hay retenciones cargadas: los pagos se registran sin retener.
          {acceso.administra && ' Cargalas con la norma que rige y desde qué fecha, y después sus reglas.'}
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-borde rounded-md border border-borde">
          {tipos.map((t) => {
            const v = t.vigente;
            return (
              <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                <span>
                  <span className="block font-medium">
                    {t.nombre}
                    {!t.activa && <span className="ml-2 text-xs font-normal text-suave">(dada de baja)</span>}
                  </span>
                  <span className="block text-xs text-suave">{t.organismo}</span>
                  {v ? (
                    <span className="block text-xs text-suave">
                      Hoy: versión vigente {textoVigencia(v.desde, v.hasta)} · {resumenReglas(v.reglas)}
                      {v.norma && ` · ${v.norma}`}
                      {v.reglas.length === 0 && t.activa && (
                        <span className="block text-amber-900">La versión vigente no tiene reglas: no se retiene.</span>
                      )}
                    </span>
                  ) : (
                    t.activa && (
                      <span className="block text-xs text-amber-900">
                        Hoy no tiene una versión vigente: no se retiene. Agregá una versión.
                      </span>
                    )
                  )}
                </span>
                <span className="flex flex-wrap gap-2">
                  <Link
                    href={`/tesoreria/retenciones/parametros/${t.id}`}
                    className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
                  >
                    Conceptos, versiones y reglas
                    <span className="sr-only"> de {t.nombre}</span>
                  </Link>
                  {acceso.administra && <FormularioRetencion tipo={t} hoy={acceso.hoy} />}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
