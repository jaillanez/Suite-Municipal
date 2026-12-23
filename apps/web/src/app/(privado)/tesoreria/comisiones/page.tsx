import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoMes } from '@/components/CampoFecha';
import { avisoComisionLote, leerMes, porcentajeTexto, type ComisionesApi } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { Imprimir } from '../Imprimir';
import { accesoBancos, accesoCaja, leer } from '../datos';

export const metadata: Metadata = { title: 'Comisiones de recaudación' };

const MESES = [
  'enero',
  'febrero',
  'marzo',
  'abril',
  'mayo',
  'junio',
  'julio',
  'agosto',
  'septiembre',
  'octubre',
  'noviembre',
  'diciembre',
];

export default async function Comisiones({ searchParams }: { searchParams: Promise<{ mes?: string }> }) {
  const { mes: pedido } = await searchParams;
  const acceso = await accesoBancos();
  if (!acceso.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {acceso.mensaje}
      </p>
    );
  }
  if (!acceso.datos.ve) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Las comisiones las consultan Tesorería, Contaduría y Auditoría.
      </p>
    );
  }
  const caja = await accesoCaja();
  const hoy = caja.ok ? caja.datos.hoy : new Date().toISOString().slice(0, 10);
  const [anio, mes] = leerMes(pedido) ?? [Number(hoy.slice(0, 4)), Number(hoy.slice(5, 7))];
  const valor = `${anio}-${String(mes).padStart(2, '0')}`;
  const r = await leer<ComisionesApi>(
    `/api/v1/bancos/comisiones?anio=${anio}&mes=${mes}`,
    'No pudimos armar el listado de comisiones.',
  );
  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-borde bg-white p-4 print:border-0 print:p-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold">
            Comisiones de recaudación de {MESES[mes - 1]} de {anio}
          </h2>
          <div className="flex flex-wrap items-center gap-2 print:hidden">
            <a
              href={`/tesoreria/comisiones/csv?anio=${anio}&mes=${mes}`}
              className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm"
            >
              Descargar para Excel
            </a>
            <Imprimir />
          </div>
        </div>
        <p className="mt-1 text-sm text-suave">
          Lo que cobró cada canal en el mes, para armar el expediente de gasto: las comisiones (e IVA) que el banco
          debitó aparte y las que descontó de lo acreditado (bruto menos neto). Sale de la conciliación
          de cada cuenta.
        </p>
        <form method="get" className="mt-3 flex flex-wrap items-end gap-2 print:hidden">
          <div>
            <label htmlFor="cm-mes" className="block text-sm font-medium">
              Mes
            </label>
            <CampoMes
              id="cm-mes"
              name="mes"
              defaultValue={valor}
              className="mt-1 rounded-md border border-borde px-2 py-1.5"
            />
          </div>
          <button type="submit" className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white">
            Ver
          </button>
        </form>
      </section>

      {!r.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {r.mensaje}
        </p>
      ) : (
        <>
          {r.datos.sin_bruto > 0 && (
            <p role="status" className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              Hay {r.datos.sin_bruto} cobro(s) de canales que acreditan el neto sin el bruto cargado: su comisión todavía
              no entra en este listado. Cargá el bruto desde la conciliación de la cuenta (
              <Link href="/tesoreria/conciliaciones" className="underline">
                Conciliaciones
              </Link>
              ).
            </p>
          )}
          {r.datos.sin_registrar > 0 && (
            <p role="status" className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              Hay {r.datos.sin_registrar} conciliación(es) de empresas que descuentan, con una diferencia que no se
              registró como comisión: no están en este listado. Si era la comisión, marcala en{' '}
              <Link href="/tesoreria/diferencias" className="underline">
                Diferencias
              </Link>{' '}
              con «Cambiar destino».
            </p>
          )}
          {r.datos.canales.length === 0 ? (
            <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
              No hay comisiones registradas en {MESES[mes - 1]} de {anio}. Se registran desde la conciliación, con
              «Conciliar automáticamente» o «Ver el día».
            </p>
          ) : (
            <section className="space-y-4 rounded-lg border border-borde bg-white p-4 text-sm">
              {r.datos.canales.map((c) => (
                <div key={c.canal}>
                  <h3 className="flex flex-wrap justify-between gap-2 font-semibold">
                    <span>{c.canal}</span>
                    <span className="whitespace-nowrap">{pesos(c.total)}</span>
                  </h3>
                  <div className="mt-1 overflow-x-auto">
                    <table className="w-full min-w-[36rem]">
                      <caption className="sr-only">Comisiones de {c.canal}</caption>
                      <thead className="bg-fondo text-left text-xs">
                        <tr>
                          <th scope="col" className="px-2 py-1">
                            Fecha
                          </th>
                          <th scope="col" className="px-2 py-1">
                            Concepto del banco
                          </th>
                          <th scope="col" className="px-2 py-1">
                            Cómo
                          </th>
                          <th scope="col" className="px-2 py-1 text-right">
                            Importe
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-borde">
                        {c.filas.map((f) => (
                          <tr key={`${f.movimiento_id}-${f.como}`}>
                            <td className="px-2 py-1 whitespace-nowrap">{fechaCalendario(f.fecha)}</td>
                            <td className="px-2 py-1">
                              {f.concepto}
                              <span className="block text-xs text-suave">
                                {f.banco}
                                {f.comprobante ? ` · ${f.comprobante}` : ''}
                              </span>
                              {f.lote && (
                                <span className="block text-xs text-suave">
                                  {f.lote.lotes === 0
                                    ? 'No se reconoce de qué depósito es.'
                                    : `${f.lote.lotes === 1 ? 'Del depósito de' : `De ${f.lote.lotes} depósitos por`} ${pesos(f.lote.total_lotes)}${
                                        f.lote.coincide && f.lote.tasa ? ` · ${porcentajeTexto(f.lote.tasa)} %` : ''
                                      }`}
                                  {avisoComisionLote(f.lote) && (
                                    <span className="block text-amber-900">{avisoComisionLote(f.lote)}</span>
                                  )}
                                </span>
                              )}
                            </td>
                            <td className="px-2 py-1">{f.como}</td>
                            <td className="px-2 py-1 text-right whitespace-nowrap">{pesos(f.importe)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
              <p className="flex justify-between border-t border-borde pt-2 font-semibold">
                <span>Total del mes</span>
                <span className="whitespace-nowrap">{pesos(r.datos.total)}</span>
              </p>
            </section>
          )}
          {(r.datos.control.length > 0 || r.datos.cargadas.length > 0) && (
            <section
              aria-labelledby="t-control"
              className="space-y-3 rounded-lg border border-borde bg-white p-4 text-sm"
            >
              <h3 id="t-control" className="font-semibold">
                Control con el libro del sistema anterior
              </h3>
              <p className="text-suave">
                Ese libro ya trae las comisiones, juntas a fin de mes. Por eso acá no se agrega ningún movimiento: sirve
                para ver si lo que cargaron es lo que descontó cada empresa.
              </p>
              {r.datos.control.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[42rem]">
                    <caption className="sr-only">Comisión del mes por empresa</caption>
                    <thead className="bg-fondo text-left text-xs">
                      <tr>
                        <th scope="col" className="px-2 py-1">
                          Empresa
                        </th>
                        <th scope="col" className="px-2 py-1 text-right">
                          Cobrado según el libro
                        </th>
                        <th scope="col" className="px-2 py-1 text-right">
                          Comisión por el porcentaje
                        </th>
                        <th scope="col" className="px-2 py-1 text-right">
                          Registrada al conciliar
                        </th>
                        <th scope="col" className="px-2 py-1 text-right">
                          Cargada en ese libro
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-borde">
                      {r.datos.control.map((c) => (
                        <tr key={c.canal}>
                          <td className="px-2 py-1">{c.canal}</td>
                          <td className="px-2 py-1 text-right whitespace-nowrap">{pesos(c.cobrado)}</td>
                          <td className="px-2 py-1 text-right whitespace-nowrap">
                            {c.esperada !== null && c.porcentaje !== null
                              ? `${pesos(c.esperada)} (${porcentajeTexto(c.porcentaje)} %)`
                              : 'Sin porcentaje'}
                          </td>
                          <td className="px-2 py-1 text-right whitespace-nowrap">{pesos(c.registrada)}</td>
                          <td className="px-2 py-1 text-right whitespace-nowrap">
                            {c.cargada !== null ? pesos(c.cargada) : 'No se reconoce'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {r.datos.cargadas.length > 0 && (
                <div>
                  <h4 className="font-medium">«Comisiones Bancarias» de ese libro en el mes</h4>
                  <ul className="mt-1 divide-y divide-borde">
                    {r.datos.cargadas.map((x, i) => (
                      <li key={i} className="flex flex-wrap justify-between gap-2 py-1">
                        <span>
                          {fechaCalendario(x.fecha)} · {x.banco}
                          {x.canal ? ` · coincide con ${x.canal}` : ''}
                        </span>
                        <span className="whitespace-nowrap">{pesos(x.importe)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
