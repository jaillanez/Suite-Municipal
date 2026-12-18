import type { Metadata } from 'next';
import Link from 'next/link';

import type { LibroApi } from '@/lib/bancos';
import type { FiltroLibro } from '@/lib/bancos';
import { fechaValida, filtrarMovimientos, primeroDelMes } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { parametro, type Parametros } from '../../../expedientes/datos';
import { ImportarLibro, NuevoMovimiento } from '../../FormulariosFondos';
import { Imprimir } from '../../Imprimir';
import { accesoBancos, accesoCaja, leer } from '../../datos';
import { FiltroPeriodo } from './FiltroPeriodo';
import { TablaLibro } from './TablaLibro';

export const metadata: Metadata = { title: 'Libro banco' };

export default async function LibroBanco({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Parametros>;
}) {
  const { id } = await params;
  const p = await searchParams;
  const [acceso, caja] = await Promise.all([accesoBancos(), accesoCaja()]);
  const hoy = caja.ok ? caja.datos.hoy : new Date().toISOString().slice(0, 10);
  const hasta = fechaValida(parametro(p, 'hasta', 10)) ?? hoy;
  const desde = fechaValida(parametro(p, 'desde', 10)) ?? primeroDelMes(hasta);
  const r = await leer<LibroApi>(
    `/api/v1/bancos/cuentas/${encodeURIComponent(id)}/libro?desde=${desde}&hasta=${hasta}`,
    'No pudimos cargar el libro banco.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const l = r.datos;
  const estado = parametro(p, 'estado', 20);
  const filtro: FiltroLibro = {
    texto: parametro(p, 'texto', 100),
    tipo: parametro(p, 'tipo', 100),
    estado: estado === 'sin_conciliar' || estado === 'conciliado' || estado === 'anulado' ? estado : '',
    importe: parametro(p, 'importe', 30),
  };
  const filtrando = Boolean(filtro.texto.trim() || filtro.tipo || filtro.estado || filtro.importe.trim());
  const movimientos = filtrarMovimientos(l.movimientos, filtro);
  const consulta = (formato: string) =>
    `/tesoreria/bancos/${encodeURIComponent(id)}/descargar?${new URLSearchParams({
      formato,
      desde,
      hasta,
      ...Object.fromEntries(Object.entries(filtro).filter(([, v]) => v)),
    })}`;
  const tipos = [...new Set(l.movimientos.map((m) => m.tipo_etiqueta))].sort((a, b) => a.localeCompare(b, 'es'));
  const opera = acceso.ok && acceso.datos.opera && l.activa && l.libro_abierto;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href="/tesoreria/bancos" className="text-sm text-marca-700 underline">
          Volver a Bancos
        </Link>
        <div className="flex flex-wrap gap-2">
          {opera && <ImportarLibro cuenta={l.cuenta_id} />}
          {opera && acceso.ok && <NuevoMovimiento cuenta={l.cuenta_id} tipos={acceso.datos.tipos_manuales} hoy={hoy} />}
          {l.libro_abierto && (
            <>
              <a
                href={consulta('xlsx')}
                className="rounded-md border border-borde bg-white px-4 py-2 text-sm font-medium"
              >
                Descargar Excel
              </a>
              <a
                href={consulta('pdf')}
                className="rounded-md border border-borde bg-white px-4 py-2 text-sm font-medium"
              >
                Descargar PDF
              </a>
            </>
          )}
          <Imprimir />
        </div>
      </div>
      <FiltroPeriodo key={`${desde}|${hasta}`} desde={desde} hasta={hasta} hoy={hoy} filtro={filtro} tipos={tipos} />

      <article className="rounded-lg border border-borde bg-white text-sm print:border-0">
        <header className="flex flex-wrap items-start justify-between gap-3 p-4">
          <div>
            <h2 className="text-lg font-semibold">Libro banco: {l.cuenta}</h2>
            {l.denominacion && <p className="text-suave">{l.denominacion}</p>}
            <p className="text-suave">
              Del {fechaCalendario(l.desde)} al {fechaCalendario(l.hasta)}
            </p>
          </div>
          {l.libro_abierto && (
            <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-right sm:grid-cols-4">
              {[
                { etiqueta: 'Saldo anterior', valor: pesos(l.saldo_anterior), clase: '' },
                { etiqueta: 'Entró', valor: pesos(l.ingresos), clase: 'text-exito' },
                { etiqueta: 'Salió', valor: pesos(l.egresos), clase: 'text-error' },
                { etiqueta: 'Saldo final', valor: pesos(l.saldo_final), clase: 'font-semibold' },
              ].map((x) => (
                <div key={x.etiqueta}>
                  <dt className="text-xs text-suave">{x.etiqueta}</dt>
                  <dd className={x.clase}>{x.valor}</dd>
                </div>
              ))}
            </dl>
          )}
        </header>
        {!l.libro_abierto ? (
          <p className="p-4 pt-0 text-amber-900">Falta abrir el libro con el saldo inicial (en Bancos).</p>
        ) : l.movimientos.length === 0 ? (
          <p className="p-4 pt-0 text-suave">No hay movimientos en ese período.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 pb-3 text-xs text-suave">
              <p>
                «Sin conciliar»: todavía no se encontró en el extracto del banco. «Conciliado»: ya se controló contra el
                extracto.
              </p>
              {filtrando && (
                <p className="print:hidden">
                  Mostrando {movimientos.length} de {l.movimientos.length} movimientos.{' '}
                  <Link
                    href={`/tesoreria/bancos/${encodeURIComponent(id)}?desde=${desde}&hasta=${hasta}`}
                    className="text-marca-700 underline"
                  >
                    Quitar filtros
                  </Link>
                </p>
              )}
            </div>
            {movimientos.length === 0 ? (
              <p className="p-4 pt-0 text-suave">Ningún movimiento del período coincide con la búsqueda.</p>
            ) : (
              <TablaLibro
                key={`${desde}|${hasta}|${filtrando}`}
                mostrados={movimientos}
                todos={l.movimientos}
                opera={Boolean(opera)}
                abiertos={filtrando}
              />
            )}
          </>
        )}
      </article>
    </div>
  );
}
