import type { Metadata } from 'next';
import Link from 'next/link';

import type { AsientosApi, CanalApi, CanalesApi, ConciliacionApi, MovimientoApi } from '@/lib/bancos';
import { claseSentido, explicarDiferenciaCanal, filtrarPendientes, filtrarRenglones, leerFiltroConciliacion, sumar } from '@/lib/bancos';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';
import { pesos } from '@/lib/presupuesto';

import {
  AgregarRenglon,
  Automatico,
  CargarBruto,
  CerrarConciliacion,
  ConciliarCanal,
  ConciliarCasiIguales,
  ConciliarGrupo,
  Desvincular,
  EditarSaldos,
  ImportarRenglones,
  QuitarRenglon,
  RegistrarComisiones,
  RegistrarRecaudacion,
  RegistrarRenglon,
  Vincular,
} from '../../FormulariosFondos';
import { parametro, type Parametros } from '../../../expedientes/datos';
import { Imprimir } from '../../Imprimir';
import { accesoBancos, leer } from '../../datos';

export const metadata: Metadata = { title: 'Conciliación bancaria' };

function Fila({ etiqueta, valor, fuerte = false }: { etiqueta: string; valor: string; fuerte?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 py-1">
      <dt className="text-suave">{etiqueta}</dt>
      <dd className={`text-right whitespace-nowrap ${fuerte ? 'font-semibold' : ''}`}>{valor}</dd>
    </div>
  );
}

function Movimiento({ m, canales, opera }: { m: MovimientoApi; canales: CanalApi[]; opera: boolean }) {
  const canal = m.canal_id ? canales.find((c) => c.id === m.canal_id) : undefined;
  return (
    <span className="block text-xs text-suave">
      Libro: {fechaCalendario(m.fecha)} · {m.concepto}
      {m.comprobante ? ` · ${m.comprobante}` : ''} ·{' '}
      <span className="whitespace-nowrap">{pesos(m.importe_con_signo)}</span>
      {m.tipo === 'recaudacion' && (
        <span className="mt-0.5 flex flex-wrap items-center gap-2">
          <span>
            {canal?.nombre ?? 'Recaudación'}
            {m.bruto ? (
              <>
                {' '}
                · bruto <span className="whitespace-nowrap">{pesos(m.bruto)}</span>, comisión{' '}
                <span className="whitespace-nowrap">{pesos(sumar([m.bruto, `-${m.importe}`]))}</span>
              </>
            ) : canal?.acredita === 'neto' ? (
              <span className="text-amber-900"> · falta el bruto de la liquidación</span>
            ) : null}
          </span>
          {opera && !m.anulado && (m.bruto || canal?.acredita === 'neto') && (
            <span className="print:hidden">
              <CargarBruto movimiento={m} canal={canal} />
            </span>
          )}
        </span>
      )}
      {m.tipo === 'comision_recaudacion' && canal && <span className="block">Comisión de {canal.nombre}</span>}
    </span>
  );
}

const CAMPO = 'mt-1 rounded-md border border-borde bg-white px-3 py-2';

export default async function Conciliacion({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Parametros>;
}) {
  const { id } = await params;
  const p = await searchParams;
  const filtro = leerFiltroConciliacion(
    Object.fromEntries(['estado', 'texto', 'importe', 'desde', 'hasta'].map((k) => [k, parametro(p, k, 100)])),
  );
  const [r, acceso, municipio, asientos, listaCanales] = await Promise.all([
    leer<ConciliacionApi>(
      `/api/v1/bancos/conciliaciones/${encodeURIComponent(id)}`,
      'No pudimos cargar la conciliación.',
    ),
    accesoBancos(),
    datosMunicipio(),
    leer<AsientosApi>(
      `/api/v1/bancos/conciliaciones/${encodeURIComponent(id)}/asientos`,
      'No pudimos armar los asientos propuestos.',
    ),
    leer<CanalesApi>('/api/v1/bancos/canales', 'No pudimos cargar los canales de recaudación.'),
  ]);
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const d = r.datos;
  const res = d.resumen;
  const opera = d.puede_operar;
  const tipos = acceso.ok ? acceso.datos.tipos_desde_renglon : { ingreso: [], egreso: [] };
  const sueltos = d.renglones.filter((x) => x.grupo_id === null).length;
  const conCanal = d.renglones.filter((x) => x.grupo_id === null && x.canal_id !== null).length;
  const comisiones = d.renglones.filter(
    (x) => x.grupo_id === null && x.canal_id !== null && Number(x.importe) < 0 && x.fecha >= d.fecha_inicio_libro,
  ).length;
  const canales = listaCanales.ok ? listaCanales.datos.canales : [];
  const activos = canales.filter((c) => c.activo);
  const renglones = filtrarRenglones(d.renglones, filtro);
  const pendientes = filtrarPendientes(d.pendientes, filtro);
  const buscando = Boolean(filtro.texto.trim() || filtro.importe.trim() || filtro.desde || filtro.hasta);
  const filtrando = buscando || filtro.estado !== 'sin_conciliar';
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href="/tesoreria/conciliaciones" className="text-sm text-marca-700 underline">
          Volver a Conciliaciones
        </Link>
        <div className="flex flex-wrap gap-2">
          {opera && (
            <>
              <ImportarRenglones extracto={d.id} />
              <AgregarRenglon extracto={d.id} desde={d.desde} hasta={d.hasta} />
              {comisiones > 0 && <RegistrarComisiones extracto={d.id} cantidad={comisiones} />}
              {conCanal > 0 && !d.libro_importado && <RegistrarRecaudacion extracto={d.id} cantidad={conCanal} />}
              {sueltos > 0 && <Automatico extracto={d.id} dias={d.tolerancia_dias} />}
              {d.casi_iguales.length > 0 && (
                <ConciliarCasiIguales extracto={d.id} parejas={d.casi_iguales} tolerancia={d.tolerancia_importe} />
              )}
              <ConciliarGrupo
                extracto={d.id}
                sueltos={d.renglones.filter((x) => x.grupo_id === null)}
                libres={d.pendientes}
              />
              {sueltos === 0 && res.concilia && d.renglones.length > 0 && <CerrarConciliacion extracto={d.id} />}
            </>
          )}
          <Imprimir />
        </div>
      </div>

      <article className="space-y-5 rounded-lg border border-borde bg-white p-5 text-sm print:border-0 print:p-0">
        <header className="flex flex-col gap-2 border-b border-borde pb-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-base font-semibold uppercase">
              Municipalidad{municipio ? ` de ${municipio.nombre}` : ''} · Tesorería
            </p>
            <h2 className="text-lg font-semibold">Conciliación bancaria</h2>
            <p>
              {d.cuenta}
              {d.denominacion ? ` (${d.denominacion})` : ''}
            </p>
            <p className="text-suave">
              Del {fechaCalendario(d.desde)} al {fechaCalendario(d.hasta)}
            </p>
          </div>
          <div className="text-xs text-suave sm:text-right">
            {d.cerrado ? (
              <p className="font-medium text-exito">
                Cerrada por {d.cerrado_por}
                {d.cerrado_en ? `, ${fechaHora(d.cerrado_en)}` : ''}
              </p>
            ) : (
              <p className="font-medium text-amber-900">En curso</p>
            )}
            <p>Cargada por {d.creado_por}</p>
          </div>
        </header>

        <div className="grid gap-5 md:grid-cols-2">
          <section aria-labelledby="t-res">
            <h3 id="t-res" className="font-semibold">
              Resultado al {fechaCalendario(d.hasta)}
            </h3>
            <dl className="mt-2 divide-y divide-borde">
              <Fila etiqueta="Saldo según el libro" valor={pesos(res.saldo_libro)} />
              <Fila etiqueta="− Ingresos que el banco todavía no acreditó" valor={pesos(res.ingresos_pendientes)} />
              <Fila etiqueta="+ Egresos que el banco todavía no debitó" valor={pesos(res.egresos_pendientes)} />
              {Number(res.diferencias_canal) !== 0 && (
                <Fila
                  etiqueta="− Diferencia de los cobros por canal (libro − banco)"
                  valor={pesos(res.diferencias_canal)}
                />
              )}
              <Fila etiqueta="Saldo del libro ajustado" valor={pesos(res.saldo_ajustado)} fuerte />
              <Fila etiqueta="Saldo según el extracto" valor={pesos(res.saldo_extracto)} fuerte />
            </dl>
            <h4 className="mt-4 text-xs font-semibold text-suave uppercase">Desde el saldo del banco</h4>
            <dl className="mt-1 divide-y divide-borde">
              <Fila etiqueta="Saldo según el extracto" valor={pesos(res.saldo_extracto)} />
              <Fila etiqueta="+ Depósitos en tránsito" valor={pesos(res.ingresos_pendientes)} />
              <Fila etiqueta="− Cheques y pagos no debitados" valor={pesos(res.egresos_pendientes)} />
              {Number(res.diferencias_canal) !== 0 && (
                <Fila etiqueta="+ Diferencia de los cobros por canal" valor={pesos(res.diferencias_canal)} />
              )}
              <Fila
                etiqueta="Saldo conciliado (tiene que dar el del libro)"
                valor={pesos(
                  sumar([
                    res.saldo_extracto,
                    res.ingresos_pendientes,
                    `-${res.egresos_pendientes}`,
                    res.diferencias_canal,
                  ]),
                )}
                fuerte
              />
            </dl>
            <p
              role="status"
              className={`mt-2 rounded-md px-3 py-2 ${
                res.concilia ? 'bg-green-50 text-exito' : 'bg-amber-50 text-amber-900'
              }`}
            >
              {res.concilia
                ? 'El libro y el banco coinciden.'
                : `Diferencia: ${pesos(res.diferencia)}. ${sueltos > 0 ? `Quedan ${sueltos} renglón(es) del extracto sin conciliar.` : ''}`}
            </p>
          </section>
          <section aria-labelledby="t-ext">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="t-ext" className="font-semibold">
                Extracto del banco
              </h3>
              {opera && (
                <span className="print:hidden">
                  <EditarSaldos extracto={d.id} inicial={d.saldo_inicial} final={d.saldo_final} />
                </span>
              )}
            </div>
            <dl className="mt-2 divide-y divide-borde">
              <Fila etiqueta="Saldo inicial" valor={pesos(d.saldo_inicial)} />
              <Fila etiqueta="Saldo inicial + renglones" valor={pesos(res.renglones_extracto)} />
              <Fila etiqueta="Saldo final cargado" valor={pesos(d.saldo_final)} fuerte />
            </dl>
            {!res.extracto_cuadra && (
              <p role="alert" className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-amber-900">
                El extracto no cuadra: revisá los saldos o los renglones cargados (puede faltar alguno).
              </p>
            )}
          </section>
        </div>

        {d.canales_mes.length > 0 && (
          <section aria-labelledby="t-canales" className="print:hidden">
            <h3 id="t-canales" className="font-semibold">
              Cobros por canal: conciliar por el total del mes
            </h3>
            <p className="mt-1 text-suave">
              El libro carga lo cobrado cada día y el banco acredita por lote, otro día y a veces neto: renglón por
              renglón no coinciden. Se pueden conciliar por el total del mes; la diferencia queda en el resultado y pasa
              al mes siguiente.
            </p>
            <div className="mt-2 overflow-x-auto">
              <table className="w-full text-left">
                <thead className="border-b border-borde text-xs text-suave">
                  <tr>
                    <th scope="col" className="px-2 py-1.5">
                      Canal
                    </th>
                    <th scope="col" className="px-2 py-1.5 text-right">
                      Banco
                    </th>
                    <th scope="col" className="px-2 py-1.5 text-right">
                      Libro
                    </th>
                    <th scope="col" className="px-2 py-1.5 text-right">
                      Diferencia del mes
                    </th>
                    <th scope="col" className="px-2 py-1.5 text-right">
                      Meses anteriores
                    </th>
                    <th scope="col" className="px-2 py-1.5">
                      <span className="sr-only">Acciones</span>
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borde">
                  {d.canales_mes.map((c) => (
                    <tr key={c.canal_id}>
                      <td className="px-2 py-1.5 align-top">{c.nombre}</td>
                      <td className="px-2 py-1.5 text-right align-top whitespace-nowrap">
                        {pesos(c.total_banco)}
                        <span className="block text-xs text-suave">{c.renglones} renglón(es)</span>
                      </td>
                      <td className="px-2 py-1.5 text-right align-top whitespace-nowrap">
                        {pesos(c.total_libro)}
                        <span className="block text-xs text-suave">{c.movimientos} movimiento(s)</span>
                      </td>
                      <td className="px-2 py-1.5 text-right align-top">
                        <span className="whitespace-nowrap">{pesos(c.diferencia)}</span>
                        <span className="block text-xs text-suave">{explicarDiferenciaCanal(c.diferencia)}</span>
                      </td>
                      <td className="px-2 py-1.5 text-right align-top whitespace-nowrap">
                        {pesos(c.diferencia_anterior)}
                      </td>
                      <td className="px-2 py-1.5 text-right align-top">
                        {opera && <ConciliarCanal extracto={d.id} canal={c} />}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        <form
          aria-label="Filtrar renglones y partidas pendientes"
          className="flex flex-wrap items-end gap-3 rounded-md border border-borde bg-fondo p-3 print:hidden"
        >
          <div>
            <label htmlFor="fc-estado" className="block text-sm font-medium">
              Mostrar
            </label>
            <select id="fc-estado" name="estado" defaultValue={filtro.estado} className={CAMPO}>
              <option value="sin_conciliar">Solo sin conciliar</option>
              <option value="conciliado">Solo conciliados</option>
              <option value="todos">Todos</option>
            </select>
          </div>
          <div className="min-w-56 flex-1">
            <label htmlFor="fc-texto" className="block text-sm font-medium">
              Buscar en concepto o comprobante
            </label>
            <input
              id="fc-texto"
              name="texto"
              type="search"
              defaultValue={filtro.texto}
              placeholder="Ej.: DEBIN o 0201811973"
              className={`${CAMPO} w-full`}
            />
          </div>
          <div>
            <label htmlFor="fc-importe" className="block text-sm font-medium">
              Importe exacto
            </label>
            <input
              id="fc-importe"
              name="importe"
              inputMode="decimal"
              defaultValue={filtro.importe}
              placeholder="Ej.: 60.751,35"
              className={`${CAMPO} w-40`}
            />
          </div>
          <div>
            <label htmlFor="fc-desde" className="block text-sm font-medium">
              Fecha desde
            </label>
            <input id="fc-desde" name="desde" type="date" defaultValue={filtro.desde} className={CAMPO} />
          </div>
          <div>
            <label htmlFor="fc-hasta" className="block text-sm font-medium">
              Fecha hasta
            </label>
            <input id="fc-hasta" name="hasta" type="date" defaultValue={filtro.hasta} className={CAMPO} />
          </div>
          <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
            Filtrar
          </button>
          {filtrando && (
            <Link
              href={`/tesoreria/conciliaciones/${encodeURIComponent(id)}?estado=todos`}
              className="px-1 py-2 text-sm text-marca-700 underline"
            >
              Ver todo
            </Link>
          )}
        </form>

        <section aria-labelledby="t-renglones">
          <h3 id="t-renglones" className="font-semibold">
            Renglones del extracto{' '}
            {renglones.length === d.renglones.length
              ? `(${d.renglones.length})`
              : `(${renglones.length} de ${d.renglones.length}${
                  filtro.estado === 'sin_conciliar'
                    ? ', solo los sin conciliar'
                    : filtro.estado === 'conciliado'
                      ? ', solo los conciliados'
                      : ''
                })`}
          </h3>
          {d.renglones.length === 0 ? (
            <p className="mt-2 text-suave">
              Todavía no hay renglones. Pegalos desde la planilla del banco o subí el archivo con «Pegar o subir
              renglones».
            </p>
          ) : renglones.length === 0 ? (
            <p className="mt-2 text-suave">
              {filtro.estado === 'sin_conciliar' && !buscando
                ? 'No quedan renglones sin conciliar.'
                : 'Ningún renglón coincide con el filtro.'}
            </p>
          ) : (
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-[40rem] print:min-w-0">
                <caption className="sr-only">Renglones del extracto y su movimiento del libro</caption>
                <thead className="bg-fondo text-left">
                  <tr>
                    <th scope="col" className="px-2 py-1.5">
                      Fecha
                    </th>
                    <th scope="col" className="px-2 py-1.5">
                      Concepto del banco
                    </th>
                    <th scope="col" className="px-2 py-1.5 text-right">
                      Importe
                    </th>
                    <th scope="col" className="px-2 py-1.5">
                      Conciliación
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borde">
                  {renglones.map((x) => (
                    <tr key={x.id}>
                      <td className="px-2 py-1.5 align-top whitespace-nowrap">{fechaCalendario(x.fecha)}</td>
                      <td className="px-2 py-1.5 align-top">
                        {x.concepto}
                        {x.comprobante && <span className="block text-xs text-suave">Comprobante {x.comprobante}</span>}
                        {x.canal && (
                          <span className="mt-0.5 inline-block rounded-full bg-marca-50 px-2 py-0.5 text-xs text-marca-700">
                            {Number(x.importe) > 0 ? 'Cobro' : 'Comisión'}: {x.canal}
                          </span>
                        )}
                      </td>
                      <td className={`px-2 py-1.5 text-right align-top whitespace-nowrap ${claseSentido(x.importe)}`}>
                        {pesos(x.importe)}
                      </td>
                      <td className="px-2 py-1.5 align-top">
                        {x.grupo_id ? (
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <span>
                              <span className="block text-exito">
                                Conciliado{x.automatico ? ' (automático)' : ''}
                                {x.canal_del_grupo
                                  ? ` por el total del mes de ${x.canal_del_grupo}, junto con otros ${x.renglones_del_grupo - 1} renglón(es)`
                                  : x.movimientos.length > 1
                                    ? ` con ${x.movimientos.length} movimientos`
                                    : ''}
                                {!x.canal_del_grupo &&
                                  x.renglones_del_grupo > 1 &&
                                  ` junto con otros ${x.renglones_del_grupo - 1} renglón(es)`}
                              </span>
                              {x.canal_del_grupo && x.diferencia_del_grupo !== null && (
                                <span className="block text-xs text-suave">
                                  Diferencia del mes (libro − banco): {pesos(x.diferencia_del_grupo)}
                                </span>
                              )}
                              {x.movimientos.map((m) => (
                                <Movimiento key={m.id} m={m} canales={canales} opera={opera} />
                              ))}
                            </span>
                            {opera && (
                              <span className="print:hidden">
                                <Desvincular extracto={d.id} renglon={x} />
                              </span>
                            )}
                          </div>
                        ) : (
                          <div className="space-y-1">
                            <span className="block text-amber-900">
                              {x.candidatos.length > 0
                                ? `Sin conciliar: hay ${x.candidatos.length} movimiento(s) del libro con ese importe`
                                : 'Sin conciliar: no está en el libro'}
                            </span>
                            {opera && (
                              <span className="flex flex-wrap gap-2 print:hidden">
                                <Vincular extracto={d.id} renglon={x} />
                                <RegistrarRenglon
                                  extracto={d.id}
                                  renglon={x}
                                  tipos={Number(x.importe) > 0 ? tipos.ingreso : tipos.egreso}
                                  canales={activos}
                                />
                                <QuitarRenglon extracto={d.id} renglon={x} />
                              </span>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section aria-labelledby="t-pend">
          <h3 id="t-pend" className="font-semibold">
            Partidas pendientes del libro{' '}
            {pendientes.length === d.pendientes.length
              ? `(${d.pendientes.length})`
              : `(${pendientes.length} de ${d.pendientes.length})`}
          </h3>
          <p className="mt-1 text-xs text-suave">
            Movimientos del libro hasta el {fechaCalendario(d.hasta)} que el banco todavía no registró: cheques no
            debitados, depósitos en tránsito.
          </p>
          {d.pendientes.length > 0 && pendientes.length === 0 && (
            <p className="mt-2 text-suave">Ninguna partida pendiente coincide con la búsqueda.</p>
          )}
          {pendientes.length > 0 && (
            <ul className="mt-2 divide-y divide-borde rounded-md border border-borde">
              {pendientes.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5">
                  <span>
                    {fechaCalendario(m.fecha)} · {m.concepto}
                    <span className="block text-xs text-suave">
                      {m.sentido === 'ingreso' ? 'Depósito en tránsito' : 'No debitado todavía'} · {m.tipo_etiqueta}
                      {m.comprobante ? ` · ${m.comprobante}` : ''}
                    </span>
                  </span>
                  <span className={`whitespace-nowrap ${claseSentido(m.importe_con_signo)}`}>
                    {pesos(m.importe_con_signo)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="t-asientos">
          <h3 id="t-asientos" className="font-semibold">
            Asientos propuestos
          </h3>
          <p className="mt-1 text-xs text-suave">
            Un asiento por cada movimiento del libro del {fechaCalendario(d.desde)} al {fechaCalendario(d.hasta)}, con
            las cuentas contables vinculadas en Tesorería → Configuración. Es una propuesta: Contaduría la pasa al libro
            diario desde Contabilidad → Asientos de Tesorería.
          </p>
          {!asientos.ok ? (
            <p role="alert" className="mt-2 text-sm text-error">
              {asientos.mensaje}
            </p>
          ) : (
            <>
              {asientos.datos.faltan.length > 0 && (
                <div className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                  Falta vincular la cuenta contable de: {asientos.datos.faltan.join(', ')}.{' '}
                  <Link href="/tesoreria/configuracion" className="underline print:hidden">
                    Vincular en Configuración
                  </Link>
                </div>
              )}
              {asientos.datos.asientos.length === 0 ? (
                <p className="mt-2 text-sm text-suave">No hay movimientos del libro en este período.</p>
              ) : (
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full min-w-[36rem] text-sm">
                    <thead>
                      <tr className="border-b border-borde text-left text-xs text-suave">
                        <th className="py-1.5 pr-2 font-medium">Cuenta</th>
                        <th className="py-1.5 pr-2 text-right font-medium">Debe</th>
                        <th className="py-1.5 text-right font-medium">Haber</th>
                      </tr>
                    </thead>
                    {asientos.datos.asientos.map((a) => (
                      <tbody key={a.movimiento_id} className="border-b border-borde">
                        <tr>
                          <th colSpan={3} scope="rowgroup" className="pt-2 pb-1 text-left font-medium">
                            {fechaCalendario(a.fecha)} · {a.concepto}
                            <span className="ml-2 text-xs font-normal text-suave">
                              {a.tipo}
                              {a.conciliado ? '' : ' · todavía no está en el banco'}
                              {!a.balanceado && ' · no balancea: revisá el movimiento'}
                              {a.aviso && <span className="block text-amber-900">{a.aviso}</span>}
                              {a.en_diario && ` · en el diario: asiento n.º ${a.en_diario}`}
                            </span>
                          </th>
                        </tr>
                        {a.lineas.map((l, i) => (
                          <tr key={i}>
                            <td className={`py-0.5 pr-2 ${l.haber !== '0.00' ? 'pl-6' : ''}`}>
                              {l.cuenta ?? <span className="text-amber-900">Falta vincular: {l.que}</span>}
                            </td>
                            <td className="py-0.5 pr-2 text-right whitespace-nowrap">
                              {l.debe !== '0.00' ? pesos(l.debe) : ''}
                            </td>
                            <td className="py-0.5 text-right whitespace-nowrap">
                              {l.haber !== '0.00' ? pesos(l.haber) : ''}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    ))}
                  </table>
                </div>
              )}
              {asientos.datos.sin_asiento.length > 0 && (
                <p className="mt-2 text-xs text-suave">
                  Sin asiento acá (sale con la cuenta del municipio que mandó la transferencia o con el parte de
                  Tesorería en que se confirmó): {asientos.datos.sin_asiento.join('; ')}.
                </p>
              )}
            </>
          )}
        </section>
      </article>
    </div>
  );
}
