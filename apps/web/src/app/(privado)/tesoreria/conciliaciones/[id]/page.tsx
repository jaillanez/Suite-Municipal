import type { Metadata } from "next";
import Link from "next/link";

import { CampoFecha } from "@/components/CampoFecha";
import type {
  ArmadosApi,
  AsientosApi,
  CanalApi,
  CanalesApi,
  ConciliacionApi,
  MovimientoApi,
} from "@/lib/bancos";
import {
  claseSentido,
  explicarDiferenciaCanal,
  filtrarPendientes,
  filtrarRenglones,
  leerFiltroConciliacion,
  negar,
  nombrePeriodo,
  sumar,
} from "@/lib/bancos";
import type { DiaCanalApi } from "@/lib/bancos";
import { fechaCalendario, fechaHora } from "@/lib/fechas";
import { datosMunicipio } from "@/lib/municipio";
import { pesos } from "@/lib/presupuesto";

import {
  AgregarRenglon,
  Automatico,
  CargarBruto,
  CerrarConciliacion,
  ConciliarConAjuste,
  VerDia,
  ConciliarGrupo,
  CorregirSaldoLibro,
  Desvincular,
  EditarSaldos,
  ImportarRenglones,
  QuitarRenglon,
  RegistrarRecaudacion,
  RegistrarRenglon,
  Vincular,
} from "../../FormulariosFondos";
import { parametro, type Parametros } from "../../../expedientes/datos";
import { Imprimir } from "../../Imprimir";
import { accesoBancos, leer } from "../../datos";
import {
  Apartados,
  CobrosArmados,
  ConciliarEnCobro,
  MarcarRepetido,
} from "./CobrosArmados";
import { SubirPlanilla } from "./SubirPlanilla";
import { DiaPlegable, ExpandirTodo } from "./Dias";

/** Agrupa por fecha (en el orden en que vienen) con lo que entra y lo que sale cada día. */
function porDia<T extends { fecha: string }>(
  items: T[],
  importe: (x: T) => string,
): { fecha: string; items: T[]; entra: string; sale: string }[] {
  const grupos = new Map<string, T[]>();
  for (const x of items)
    grupos.set(x.fecha, [...(grupos.get(x.fecha) ?? []), x]);
  return [...grupos.entries()].map(([fecha, lista]) => ({
    fecha,
    items: lista,
    entra: sumar(lista.map(importe).filter((v) => !v.startsWith("-"))),
    sale: sumar(lista.map(importe).filter((v) => v.startsWith("-"))),
  }));
}

export const metadata: Metadata = { title: "Conciliación bancaria" };

function Fila({
  etiqueta,
  valor,
  fuerte = false,
}: {
  etiqueta: React.ReactNode;
  valor: string;
  fuerte?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-3 py-1">
      <dt className="text-suave">{etiqueta}</dt>
      <dd
        className={`text-right whitespace-nowrap ${fuerte ? "font-semibold" : ""}`}
      >
        {valor}
      </dd>
    </div>
  );
}

/** Lo de un canal ese día en el banco y en el libro, para ver dónde está la diferencia. */
function PistaDia({ dia, canales }: { dia: DiaCanalApi; canales: CanalApi[] }) {
  const descuenta = canales.find((c) => c.id === dia.canal_id)?.acredita === "neto";
  return (
    <span className="block text-xs">
      {dia.canal} el {fechaCalendario(dia.fecha)}: banco{" "}
      {pesos(dia.total_banco)} ({dia.renglones} lote(s)), libro{" "}
      {pesos(dia.total_libro)} ({dia.movimientos} movimiento(s)).{" "}
      {dia.movimientos === 0
        ? "Buscá el cobro del libro en «Ver el día»."
        : dia.diferencia === "0.00"
        ? "Coinciden."
        : `Diferencia ${pesos(dia.diferencia)}: ${explicarDiferenciaCanal(dia.diferencia, descuenta)}.`}
    </span>
  );
}

function Movimiento({
  m,
  canales,
  opera,
}: {
  m: MovimientoApi;
  canales: CanalApi[];
  opera: boolean;
}) {
  const canal = m.canal_id
    ? canales.find((c) => c.id === m.canal_id)
    : undefined;
  return (
    <span className="block text-xs text-suave">
      Libro: {fechaCalendario(m.fecha)} · {m.concepto}
      {m.comprobante ? ` · ${m.comprobante}` : ""} ·{" "}
      <span className="whitespace-nowrap">{pesos(m.importe_con_signo)}</span>
      {m.tipo === "recaudacion" && (
        <span className="mt-0.5 flex flex-wrap items-center gap-2">
          <span>
            {canal?.nombre ?? "Recaudación"}
            {m.bruto ? (
              <>
                {" "}
                · bruto{" "}
                <span className="whitespace-nowrap">{pesos(m.bruto)}</span>,
                comisión{" "}
                <span className="whitespace-nowrap">
                  {pesos(sumar([m.bruto, `-${m.importe}`]))}
                </span>
              </>
            ) : canal?.acredita === "neto" ? (
              <span className="text-amber-900">
                {" "}
                · falta el bruto de la liquidación
              </span>
            ) : null}
          </span>
          {opera && !m.anulado && (m.bruto || canal?.acredita === "neto") && (
            <span className="print:hidden">
              <CargarBruto movimiento={m} canal={canal} />
            </span>
          )}
        </span>
      )}
      {m.tipo === "comision_recaudacion" && canal && (
        <span className="block">Comisión de {canal.nombre}</span>
      )}
    </span>
  );
}

const CAMPO = "mt-1 rounded-md border border-borde bg-white px-3 py-2";

export default async function Conciliacion({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Parametros>;
}) {
  const { id } = await params;
  const p = await searchParams;
  const pedido = leerFiltroConciliacion(
    Object.fromEntries(
      ["estado", "texto", "importe", "desde", "hasta"].map((k) => [
        k,
        parametro(p, k, 100),
      ]),
    ),
  );
  const [r, acceso, municipio, asientos, listaCanales, armados] = await Promise.all([
    leer<ConciliacionApi>(
      `/api/v1/bancos/conciliaciones/${encodeURIComponent(id)}`,
      "No pudimos cargar la conciliación.",
    ),
    accesoBancos(),
    datosMunicipio(),
    leer<AsientosApi>(
      `/api/v1/bancos/conciliaciones/${encodeURIComponent(id)}/asientos`,
      "No pudimos armar los asientos propuestos.",
    ),
    leer<CanalesApi>(
      "/api/v1/bancos/canales",
      "No pudimos cargar los canales de recaudación.",
    ),
    leer<ArmadosApi>(
      `/api/v1/bancos/conciliaciones/${encodeURIComponent(id)}/armados`,
      "No pudimos armar los cobros con sus depósitos.",
    ),
  ]);
  if (!r.ok) {
    return (
      <p
        role="alert"
        className="rounded-md border border-borde bg-white p-4 text-error"
      >
        {r.mensaje}
      </p>
    );
  }
  const d = r.datos;
  // Las fechas arrancan con el período de la conciliación (por ejemplo, 01/01 al 31/01); si quedan
  // así no filtran, para que sigan a la vista las partidas del libro de meses anteriores.
  const filtro = {
    ...pedido,
    desde: pedido.desde === d.desde ? "" : pedido.desde,
    hasta: pedido.hasta === d.hasta ? "" : pedido.hasta,
  };
  const res = d.resumen;
  const opera = d.puede_operar;
  const tipos = acceso.ok
    ? acceso.datos.tipos_desde_renglon
    : { ingreso: [], egreso: [] };
  const sueltos = d.renglones.filter((x) => x.grupo_id === null).length;
  const conCanal = d.renglones.filter(
    (x) => x.grupo_id === null && x.canal_id !== null,
  ).length;
  // Resultado: libro contra extracto y qué explica la diferencia.
  const diferenciaSaldos = sumar([res.saldo_libro, negar(res.saldo_extracto)]);
  const netoLibro = sumar(d.pendientes.map((m) => m.importe_con_signo));
  const netoDespues = sumar(
    d.conciliados_despues.map((m) => m.importe_con_signo),
  );
  const netoBanco = sumar(
    d.renglones.filter((x) => x.grupo_id === null).map((x) => x.importe),
  );
  const sinExplicar = sumar([
    diferenciaSaldos,
    negar(netoLibro),
    negar(netoDespues),
    netoBanco,
    negar(res.diferencias_canal),
  ]);
  // Con el extracto vacío o meses anteriores sin conciliar, lo «sin explicar» no es un error.
  const faltaExtracto = d.renglones.length === 0 && !res.extracto_cuadra;
  const antes = [
    ...d.abiertos_antes.map(
      (x) => `${nombrePeriodo(x.desde, x.hasta)} (en curso)`,
    ),
    ...d.huecos_antes.map(
      (x) => `${nombrePeriodo(x.desde, x.hasta)} (sin conciliación creada)`,
    ),
  ].join("; ");
  const pistasLibro = new Map(d.pistas_libro.map((p) => [p.movimiento_id, p]));
  const canales = listaCanales.ok ? listaCanales.datos.canales : [];
  const activos = canales.filter((c) => c.activo);
  // Cobros del libro que no nombran a ninguna empresa: se eligen a mano en «Ver el día».
  const sinEmpresa = d.pendientes.filter(
    (m) => m.sentido === "ingreso" && !d.canal_libro[m.id],
  );
  // Cobros del libro que el banco acreditó en varios depósitos, y movimientos con otro igual.
  const cobroDe = new Map(
    armados.ok
      ? armados.datos.propuestas.flatMap((x) =>
          x.partes.map((y) => [y.id, x] as const),
        )
      : [],
  );
  // Lo que ya separaba al libro del banco cuando empezó el libro.
  const previo =
    armados.ok && Number(armados.datos.antes_del_libro ?? 0) !== 0
      ? armados.datos.antes_del_libro
      : null;
  const repetidos = new Map(
    armados.ok ? armados.datos.repetidos.map((x) => [x.movimiento_id, x]) : [],
  );
  const renglones = filtrarRenglones(d.renglones, filtro);
  const pendientes = filtrarPendientes(d.pendientes, filtro);
  const buscando = Boolean(
    filtro.texto.trim() ||
    filtro.importe.trim() ||
    filtro.desde ||
    filtro.hasta,
  );
  const filtrando = buscando || filtro.estado !== "sin_conciliar";
  const pedidaVista = parametro(p, "vista", 20);
  const vista =
    pedidaVista === "libro" || pedidaVista === "asientos"
      ? pedidaVista
      : "banco";
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link
          href={`/tesoreria/conciliaciones?cuenta=${d.cuenta_id}`}
          className="text-sm text-marca-700 underline"
        >
          Volver a Conciliaciones
        </Link>
        <div className="flex flex-wrap gap-2">
          {opera && (
            <>
              <ImportarRenglones extracto={d.id} />
              <AgregarRenglon extracto={d.id} desde={d.desde} hasta={d.hasta} />
              {(sueltos > 0 || d.pendientes.length > 0) && (
                <Automatico extracto={d.id} dias={d.tolerancia_dias} />
              )}
              {d.renglones.length > 0 && (
                <Link
                  href={`/tesoreria/conciliaciones/${d.id}/sugerencias`}
                  className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white"
                >
                  Dame sugerencias
                </Link>
              )}
              {d.renglones.length > 0 && <SubirPlanilla extracto={d.id} desde={d.desde} />}
              {conCanal > 0 && !d.libro_importado && (
                <RegistrarRecaudacion extracto={d.id} cantidad={conCanal} />
              )}
              <ConciliarGrupo
                extracto={d.id}
                sueltos={d.renglones.filter((x) => x.grupo_id === null)}
                libres={d.pendientes}
              />
              {sueltos === 0 &&
                res.concilia &&
                d.renglones.length > 0 &&
                d.abiertos_antes.length === 0 && (
                  <CerrarConciliacion extracto={d.id} />
                )}
            </>
          )}
          <Imprimir />
        </div>
      </div>

      <article className="space-y-5 rounded-lg border border-borde bg-white p-5 text-sm print:border-0 print:p-0">
        <header className="flex flex-col gap-2 border-b border-borde pb-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-base font-semibold uppercase">
              Municipalidad{municipio ? ` de ${municipio.nombre}` : ""} ·
              Tesorería
            </p>
            <h2 className="text-lg font-semibold">Conciliación bancaria</h2>
            <p>
              {d.cuenta}
              {d.denominacion ? ` (${d.denominacion})` : ""}
            </p>
            <p className="text-suave">
              Del {fechaCalendario(d.desde)} al {fechaCalendario(d.hasta)}
            </p>
          </div>
          <div className="text-xs text-suave sm:text-right">
            {d.cerrado ? (
              <p className="font-medium text-exito">
                Cerrada{d.cerrado_en ? ` el ${fechaHora(d.cerrado_en)}` : ""}
              </p>
            ) : (
              <p className="font-medium text-amber-900">En curso</p>
            )}
          </div>
        </header>

        {opera && d.abiertos_antes.length > 0 && (
          <p className="rounded-md bg-amber-50 px-3 py-2 text-amber-900 print:hidden">
            Podés ir conciliando este período, pero se cierra después de{" "}
            {d.abiertos_antes.map((x, i) => (
              <span key={x.id}>
                {i > 0 && ", "}
                <Link
                  href={`/tesoreria/conciliaciones/${x.id}`}
                  className="underline"
                >
                  {nombrePeriodo(x.desde, x.hasta)}
                </Link>
              </span>
            ))}
            . Mientras tanto, el sistema no propone acá los movimientos del
            libro de esas fechas; a mano sí se pueden elegir.
          </p>
        )}

        <section aria-labelledby="t-res">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 id="t-res" className="font-semibold">
              Resultado al {fechaCalendario(d.hasta)}
            </h3>
            <div className="flex flex-wrap gap-2 print:hidden">
              {opera && (
                <EditarSaldos
                  extracto={d.id}
                  inicial={d.saldo_inicial}
                  final={d.saldo_final}
                />
              )}
              {d.puede_corregir_libro && (
                <CorregirSaldoLibro
                  key={res.saldo_libro}
                  extracto={d.id}
                  hasta={d.hasta}
                  saldo={res.saldo_libro}
                  inicio={d.fecha_inicio_libro}
                  saldoInicial={d.saldo_inicial_libro}
                />
              )}
            </div>
          </div>
          <dl className="mt-2 max-w-xl divide-y divide-borde">
            <Fila
              etiqueta="Saldo según el libro"
              valor={pesos(res.saldo_libro)}
              fuerte
            />
            <Fila
              etiqueta="Saldo según el extracto"
              valor={pesos(res.saldo_extracto)}
              fuerte
            />
            <Fila
              etiqueta="Diferencia"
              valor={pesos(diferenciaSaldos)}
              fuerte
            />
          </dl>
          {diferenciaSaldos !== "0.00" && (
            <>
              <h4 className="mt-3 text-xs font-semibold text-suave uppercase">
                La diferencia se explica por
              </h4>
              <dl className="mt-1 max-w-xl divide-y divide-borde">
                <Fila
                  etiqueta={`Está en el libro y no en el banco (${d.pendientes.length})`}
                  valor={pesos(netoLibro)}
                />
                {d.conciliados_despues.length > 0 && (
                  <Fila
                    etiqueta={`Está en el libro y el banco lo registró en un período posterior (${d.conciliados_despues.length})`}
                    valor={pesos(netoDespues)}
                  />
                )}
                <Fila
                  etiqueta={`Está en el banco y no en el libro (${sueltos})`}
                  valor={pesos(negar(netoBanco))}
                />
                {Number(res.diferencias_canal) !== 0 && (
                  <Fila
                    etiqueta={
                      <Link href={`/tesoreria/diferencias?cuenta=${d.cuenta_id}`} className="underline">
                        Diferencias al conciliar por empresa (ver la lista)
                      </Link>
                    }
                    valor={pesos(res.diferencias_canal)}
                  />
                )}
                <Fila
                  etiqueta="Sin explicar"
                  valor={pesos(sinExplicar)}
                  fuerte
                />
              </dl>
            </>
          )}
          <p
            role="status"
            className={`mt-2 max-w-xl rounded-md px-3 py-2 ${
              res.concilia && sueltos === 0
                ? "bg-green-50 text-exito"
                : "bg-amber-50 text-amber-900"
            }`}
          >
            {res.concilia && sueltos === 0
              ? "El libro y el banco coinciden."
              : faltaExtracto
                ? "Falta subir el extracto de este período: usá «Pegar o subir renglones». Hasta entonces, la diferencia no indica un error."
                : sinExplicar !== "0.00" && sinExplicar === previo
                  ? `Los ${pesos(sinExplicar)} «Sin explicar» vienen de antes del ${fechaCalendario(d.fecha_inicio_libro)}, cuando empezó el libro: el libro y el banco ya arrancaron con saldos distintos. No salen de este período.`
                : sinExplicar !== "0.00" && antes
                  ? `«Sin explicar» incluye lo que falta conciliar de antes: ${antes}. Cuando esté conciliado, tiene que quedar en ${pesos(previo ?? "0.00")}${previo ? `, que viene de antes del ${fechaCalendario(d.fecha_inicio_libro)}` : ""}.`
                  : sinExplicar !== "0.00"
                    ? `Hay ${pesos(sinExplicar)} que no aparecen en ninguna de las dos listas: revisá el saldo inicial del libro y del extracto, o si falta cargar algún renglón.`
                : "Revisá «Extracto bancario» y «Libro banco», más abajo: es lo que falta conciliar."}
          </p>
          {faltaExtracto && antes && (
            <p className="mt-2 max-w-xl rounded-md bg-amber-50 px-3 py-2 text-amber-900">
              Aunque lo subas, va a quedar una diferencia hasta conciliar lo de
              antes: {antes}.
            </p>
          )}
          {!res.extracto_cuadra && !faltaExtracto && (
            <p
              role="alert"
              className="mt-2 max-w-xl rounded-md bg-amber-50 px-3 py-2 text-amber-900"
            >
              El extracto no cuadra: el saldo inicial ({pesos(d.saldo_inicial)})
              más los renglones da {pesos(res.renglones_extracto)}, pero el
              saldo final cargado es {pesos(d.saldo_final)}. Revisá los saldos o
              si falta algún renglón.
            </p>
          )}
        </section>

        {armados.ok ? (
          <CobrosArmados
            extracto={d.id}
            desde={d.desde}
            datos={armados.datos}
          />
        ) : (
          <p role="alert" className="text-error print:hidden">
            {armados.mensaje}
          </p>
        )}

        <form
          aria-label="Filtrar renglones y partidas pendientes"
          className="flex flex-wrap items-end gap-3 rounded-md border border-borde bg-fondo p-3 print:hidden"
        >
          <input type="hidden" name="vista" value={vista} />
          <div>
            <label htmlFor="fc-estado" className="block text-sm font-medium">
              Mostrar
            </label>
            <select
              id="fc-estado"
              name="estado"
              defaultValue={filtro.estado}
              className={CAMPO}
            >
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
            <CampoFecha
              id="fc-desde"
              name="desde"
              defaultValue={filtro.desde || d.desde}
              className={CAMPO}
            />
          </div>
          <div>
            <label htmlFor="fc-hasta" className="block text-sm font-medium">
              Fecha hasta
            </label>
            <CampoFecha
              id="fc-hasta"
              name="hasta"
              defaultValue={filtro.hasta || d.hasta}
              className={CAMPO}
            />
          </div>
          <button
            type="submit"
            className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white"
          >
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

        <nav
          aria-label="Qué ver"
          className="flex flex-wrap items-end gap-1 border-b border-borde print:hidden"
        >
          {(
            [
              ["banco", `Extracto bancario (${sueltos})`],
              ["libro", `Libro banco (${d.pendientes.length})`],
              ["asientos", "Asientos propuestos"],
            ] as const
          ).map(([clave, texto]) => (
            <Link
              key={clave}
              href={`/tesoreria/conciliaciones/${encodeURIComponent(id)}?${new URLSearchParams(
                {
                  ...Object.fromEntries(
                    Object.entries({
                      ...pedido,
                      desde: filtro.desde,
                      hasta: filtro.hasta,
                    }).filter(([, v]) => v),
                  ),
                  vista: clave,
                },
              ).toString()}`}
              aria-current={vista === clave ? "page" : undefined}
              className={`-mb-px rounded-t-md border px-3 py-2 text-sm ${
                vista === clave
                  ? "border-borde border-b-white bg-white font-semibold text-marca-700"
                  : "border-transparent text-suave hover:text-marca-700"
              }`}
            >
              {texto}
            </Link>
          ))}
        </nav>
        <ExpandirTodo />

        <section
          aria-labelledby="t-renglones"
          className={vista === "banco" ? "" : "hidden print:block"}
        >
          <h3 id="t-renglones" className="font-semibold">
            Extracto bancario{" "}
            {renglones.length === d.renglones.length
              ? `(${d.renglones.length})`
              : `(${renglones.length} de ${d.renglones.length}${
                  filtro.estado === "sin_conciliar"
                    ? ""
                    : filtro.estado === "conciliado"
                      ? ", solo los conciliados"
                      : ""
                })`}
          </h3>
          {filtro.estado === "sin_conciliar" && (
            <p className="mt-1 text-xs text-suave">
              Renglones del banco que todavía no están conciliados con el
              libro.
            </p>
          )}
          {d.renglones.length === 0 ? (
            <p className="mt-2 text-suave">
              Todavía no hay renglones. Pegalos desde la planilla del banco o
              subí el archivo con «Pegar o subir renglones».
            </p>
          ) : renglones.length === 0 ? (
            <p className="mt-2 text-suave">
              {filtro.estado === "sin_conciliar" && !buscando
                ? "No quedan renglones sin conciliar."
                : "Ningún renglón coincide con el filtro."}
            </p>
          ) : (
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-[40rem] print:min-w-0">
                <caption className="sr-only">
                  Renglones del extracto y su movimiento del libro
                </caption>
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
                {porDia(renglones, (x) => x.importe).map((g) => (
                  <DiaPlegable
                    key={g.fecha}
                    fecha={g.fecha}
                    cantidad={g.items.length}
                    entra={g.entra}
                    sale={g.sale}
                    columnas={4}
                    abiertoAlEmpezar={buscando}
                  >
                    {g.items.map((x) => (
                      <tr key={x.id}>
                        <td className="px-2 py-1.5 align-top whitespace-nowrap">
                          {fechaCalendario(x.fecha)}
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          {x.concepto}
                          {x.comprobante && (
                            <span className="block text-xs text-suave">
                              Comprobante {x.comprobante}
                            </span>
                          )}
                          {x.canal && (
                            <span className="mt-0.5 inline-block rounded-full bg-marca-50 px-2 py-0.5 text-xs text-marca-700">
                              {Number(x.importe) > 0 ? "Cobro" : "Comisión"}:{" "}
                              {x.canal}
                            </span>
                          )}
                        </td>
                        <td
                          className={`px-2 py-1.5 text-right align-top whitespace-nowrap ${claseSentido(x.importe)}`}
                        >
                          {pesos(x.importe)}
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          {x.grupo_id ? (
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <span>
                                <span className="block text-exito">
                                  Conciliado
                                  {x.automatico ? " (automático)" : ""}
                                  {x.canal_del_grupo && x.en_un_cobro
                                    ? ` dentro de un cobro de ${x.canal_del_grupo}`
                                    : x.canal_del_grupo
                                    ? `${x.es_comision ? ` con lo cobrado por ${x.canal_del_grupo}` : ` por total: ${x.canal_del_grupo}`}${x.renglones_del_grupo > 1 ? `, junto con otros ${x.renglones_del_grupo - 1} renglón(es)` : ""}`
                                    : x.movimientos.length > 1
                                      ? ` con ${x.movimientos.length} movimientos`
                                      : ""}
                                  {!x.canal_del_grupo &&
                                    x.renglones_del_grupo > 1 &&
                                    ` junto con otros ${x.renglones_del_grupo - 1} renglón(es)`}
                                </span>
                                {x.canal_del_grupo &&
                                  !x.en_un_cobro &&
                                  x.diferencia_del_grupo !== null && (
                                    <span className="block text-xs text-suave">
                                      {x.es_comision
                                        ? `Comisión de ${x.canal_del_grupo}:`
                                        : "Diferencia (libro − banco):"}{" "}
                                      {pesos(x.diferencia_del_grupo)}
                                    </span>
                                  )}
                                {x.movimientos.map((m) => (
                                  <Movimiento
                                    key={m.id}
                                    m={m}
                                    canales={canales}
                                    opera={opera}
                                  />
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
                                  : cobroDe.has(x.id)
                                    ? "Sin conciliar: es parte de un cobro del libro"
                                    : d.libro_importado &&
                                        x.canal_id !== null &&
                                        Number(x.importe) > 0
                                      ? "Sin conciliar: no encontramos el cobro del libro que lo incluye"
                                      : "Sin conciliar: no está en el libro"}
                              </span>
                              <ConciliarEnCobro
                                extracto={d.id}
                                renglon={x.id}
                                cobro={cobroDe.get(x.id)}
                                opera={opera}
                              />
                              {x.parecido && x.diferencia_parecido !== null && (
                                <span className="block text-xs">
                                  Parecido en el libro:{" "}
                                  {fechaCalendario(x.parecido.fecha)} ·{" "}
                                  {x.parecido.concepto} ·{" "}
                                  {pesos(x.parecido.importe_con_signo)}{" "}
                                  (diferencia {pesos(x.diferencia_parecido)})
                                </span>
                              )}
                              {x.dia && x.primero_del_dia && !cobroDe.has(x.id) && (
                                <PistaDia dia={x.dia} canales={activos} />
                              )}
                              {x.dia && !x.primero_del_dia && !cobroDe.has(x.id) && (
                                <span className="block text-xs text-suave">
                                  Lo de {x.dia.canal} ese día está en el primer
                                  renglón del día.
                                </span>
                              )}
                              {opera && (
                                <span className="flex flex-wrap gap-2 print:hidden">
                                  {x.parecido && (
                                    <ConciliarConAjuste
                                      extracto={d.id}
                                      renglon={x}
                                    />
                                  )}
                                  {x.dia && x.primero_del_dia && (
                                    <VerDia
                                      extracto={d.id}
                                      dia={x.dia}
                                      lotes={d.renglones.filter(
                                        (y) =>
                                          y.grupo_id === null &&
                                          y.canal_id === x.dia?.canal_id &&
                                          Number(y.importe) > 0,
                                      )}
                                      cobros={d.pendientes.filter(
                                        (m) =>
                                          d.canal_libro[m.id] ===
                                          x.dia?.canal_id,
                                      )}
                                      otros={sinEmpresa}
                                      canal={activos.find(
                                        (c) => c.id === x.dia?.canal_id,
                                      )}
                                      liquidaciones={d.liquidaciones.filter(
                                        (l) => l.canal_id === x.dia?.canal_id,
                                      )}
                                      toleranciaDias={d.tolerancia_dias}
                                    />
                                  )}
                                  <Vincular extracto={d.id} renglon={x} />
                                  <RegistrarRenglon
                                    extracto={d.id}
                                    renglon={x}
                                    tipos={
                                      Number(x.importe) > 0
                                        ? tipos.ingreso
                                        : tipos.egreso
                                    }
                                    canales={activos}
                                    cobro={cobroDe.get(x.id)?.cobro}
                                    libroImportado={d.libro_importado}
                                  />
                                  <QuitarRenglon extracto={d.id} renglon={x} />
                                </span>
                              )}
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </DiaPlegable>
                ))}
              </table>
            </div>
          )}
        </section>

        <section
          aria-labelledby="t-pend"
          className={vista === "libro" ? "" : "hidden print:block"}
        >
          <h3 id="t-pend" className="font-semibold">
            Libro banco{" "}
            {pendientes.length === d.pendientes.length
              ? `(${d.pendientes.length})`
              : `(${pendientes.length} de ${d.pendientes.length})`}
          </h3>
          <p className="mt-1 text-xs text-suave">
            Movimientos del libro hasta el {fechaCalendario(d.hasta)} que el
            banco no tiene: cheques no debitados y depósitos en tránsito, o un
            error de carga.
          </p>
          {d.pendientes.length > 0 && pendientes.length === 0 && (
            <p className="mt-2 text-suave">
              Ninguna partida pendiente coincide con la búsqueda.
            </p>
          )}
          {pendientes.length > 0 && (
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-[36rem] print:min-w-0">
                <caption className="sr-only">
                  Movimientos del libro que el banco no tiene, por día
                </caption>
                <thead className="bg-fondo text-left">
                  <tr>
                    <th scope="col" className="px-2 py-1.5">
                      Movimiento del libro
                    </th>
                    <th scope="col" className="px-2 py-1.5 text-right">
                      Importe
                    </th>
                  </tr>
                </thead>
                {porDia(pendientes, (m) => m.importe_con_signo).map((g) => (
                  <DiaPlegable
                    key={g.fecha}
                    fecha={g.fecha}
                    cantidad={g.items.length}
                    entra={g.entra}
                    sale={g.sale}
                    columnas={2}
                    abiertoAlEmpezar={buscando}
                  >
                    {g.items.map((m) => (
                      <tr key={m.id}>
                        <td className="px-2 py-1.5 align-top">
                          <span>
                            {fechaCalendario(m.fecha)} · {m.concepto}
                            <span className="block text-xs text-suave">
                              {m.tipo === "ingreso_anterior" ||
                              m.tipo === "egreso_anterior"
                                ? ""
                                : m.tipo_etiqueta}
                              {m.comprobante
                                ? `${m.tipo === "ingreso_anterior" || m.tipo === "egreso_anterior" ? "" : " · "}Comprobante ${m.comprobante}`
                                : ""}
                            </span>
                            {(() => {
                              const pista = pistasLibro.get(m.id);
                              if (!pista) return null;
                              return (
                                <>
                                  {pista.parecido_importe !== null &&
                                    pista.parecido_fecha && (
                                      <span className="block text-xs">
                                        Parecido en el banco:{" "}
                                        {fechaCalendario(pista.parecido_fecha)}{" "}
                                        · {pista.parecido_concepto} ·{" "}
                                        {pesos(pista.parecido_importe)}{" "}
                                        (diferencia{" "}
                                        {pesos(
                                          pista.diferencia_parecido ?? "0",
                                        )}
                                        )
                                      </span>
                                    )}
                                  {pista.dia && <PistaDia dia={pista.dia} canales={activos} />}
                                </>
                              );
                            })()}
                            {armados.ok && opera && m.sentido === "ingreso" && (
                              <MarcarRepetido
                                extracto={d.id}
                                m={m}
                                igual={repetidos.get(m.id)}
                              />
                            )}
                          </span>
                        </td>
                        <td
                          className={`px-2 py-1.5 text-right align-top whitespace-nowrap ${claseSentido(m.importe_con_signo)}`}
                        >
                          {pesos(m.importe_con_signo)}
                        </td>
                      </tr>
                    ))}
                  </DiaPlegable>
                ))}
              </table>
            </div>
          )}
        </section>

        {armados.ok && (
          <Apartados
            extracto={d.id}
            desde={d.desde}
            lista={armados.datos.apartados}
          />
        )}

        <section
          aria-labelledby="t-asientos"
          className={vista === "asientos" ? "" : "hidden print:block"}
        >
          <h3 id="t-asientos" className="font-semibold">
            Asientos propuestos
          </h3>
          <p className="mt-1 text-xs text-suave">
            Un asiento por cada movimiento del libro del{" "}
            {fechaCalendario(d.desde)} al {fechaCalendario(d.hasta)}, con las
            cuentas contables vinculadas en Tesorería → Configuración. Es una
            propuesta: Contaduría la pasa al libro diario desde Contabilidad →
            Asientos de Tesorería.
          </p>
          {!asientos.ok ? (
            <p role="alert" className="mt-2 text-sm text-error">
              {asientos.mensaje}
            </p>
          ) : (
            <>
              {asientos.datos.faltan.length > 0 && (
                <div className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                  Falta vincular la cuenta contable de:{" "}
                  {asientos.datos.faltan.join(", ")}.{" "}
                  <Link
                    href="/tesoreria/configuracion"
                    className="underline print:hidden"
                  >
                    Vincular en Configuración
                  </Link>
                </div>
              )}
              {asientos.datos.asientos.length === 0 ? (
                <p className="mt-2 text-sm text-suave">
                  No hay movimientos del libro en este período.
                </p>
              ) : (
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full min-w-[36rem] text-sm">
                    <thead>
                      <tr className="border-b border-borde text-left text-xs text-suave">
                        <th className="py-1.5 pr-2 font-medium">Cuenta</th>
                        <th className="py-1.5 pr-2 text-right font-medium">
                          Debe
                        </th>
                        <th className="py-1.5 text-right font-medium">Haber</th>
                      </tr>
                    </thead>
                    {asientos.datos.asientos.map((a) => (
                      <tbody
                        key={a.movimiento_id}
                        className="border-b border-borde"
                      >
                        <tr>
                          <th
                            colSpan={3}
                            scope="rowgroup"
                            className="pt-2 pb-1 text-left font-medium"
                          >
                            {fechaCalendario(a.fecha)} · {a.concepto}
                            <span className="ml-2 text-xs font-normal text-suave">
                              {a.tipo}
                              {a.conciliado
                                ? ""
                                : " · todavía no está en el banco"}
                              {!a.balanceado &&
                                " · no balancea: revisá el movimiento"}
                              {a.aviso && (
                                <span className="block text-amber-900">
                                  {a.aviso}
                                </span>
                              )}
                              {a.en_diario &&
                                ` · en el diario: asiento n.º ${a.en_diario}`}
                            </span>
                          </th>
                        </tr>
                        {a.lineas.map((l, i) => (
                          <tr key={i}>
                            <td
                              className={`py-0.5 pr-2 ${l.haber !== "0.00" ? "pl-6" : ""}`}
                            >
                              {l.cuenta ?? (
                                <span className="text-amber-900">
                                  Falta vincular: {l.que}
                                </span>
                              )}
                            </td>
                            <td className="py-0.5 pr-2 text-right whitespace-nowrap">
                              {l.debe !== "0.00" ? pesos(l.debe) : ""}
                            </td>
                            <td className="py-0.5 text-right whitespace-nowrap">
                              {l.haber !== "0.00" ? pesos(l.haber) : ""}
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
                  Sin asiento acá (sale con la cuenta del municipio que mandó la
                  transferencia o con el parte de Tesorería en que se confirmó):{" "}
                  {asientos.datos.sin_asiento.join("; ")}.
                </p>
              )}
            </>
          )}
        </section>
      </article>
    </div>
  );
}
