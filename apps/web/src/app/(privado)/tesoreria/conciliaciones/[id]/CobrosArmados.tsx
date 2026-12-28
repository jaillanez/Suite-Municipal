import Link from "next/link";

import { CampoArchivo } from "@/components/CampoArchivo";
import { CLASE_CAMPO } from "@/components/Modal";
import type {
  ApartadoApi,
  ArmadosApi,
  MovimientoApi,
  ParteCobroApi,
  PropuestaCobroApi,
} from "@/lib/bancos";
import { dondeEsta, sumar } from "@/lib/bancos";
import { fechaCalendario } from "@/lib/fechas";
import { pesos } from "@/lib/presupuesto";

import { Accion } from "../../../presupuesto/Accion";
import {
  conciliarArmados,
  deshacerApartado,
  marcarRepetido,
  subirAnterior,
} from "../../acciones-fondos";

const nombre = (m: MovimientoApi) =>
  `${fechaCalendario(m.fecha)} · ${m.concepto}${m.comprobante ? ` · ${m.comprobante}` : ""}`;

export function Partes({ partes, desde }: { partes: ParteCobroApi[]; desde: string }) {
  return (
    <ul className="mt-1 divide-y divide-borde text-xs">
      {partes.map((p) => {
        const donde = dondeEsta(p, desde);
        return (
          <li key={p.id} className="flex justify-between gap-2 py-1">
            <span className="min-w-0 break-words">
              Banco: {fechaCalendario(p.fecha)}
              {p.comprobante ? ` · ${p.comprobante}` : ""}
              {donde && <span className="text-suave"> ({donde})</span>}
            </span>
            <span className="whitespace-nowrap">{pesos(p.importe)}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** Cobros del libro que el banco acreditó en varios depósitos, a veces en meses distintos. */
export function CobrosArmados({
  extracto,
  desde,
  datos,
}: {
  extracto: string;
  desde: string;
  datos: ArmadosApi;
}) {
  const { propuestas, opera } = datos;
  if (propuestas.length === 0 && !(opera && datos.pide_anterior)) return null;
  return (
    <section
      aria-labelledby="t-armados"
      className="rounded-md border border-marca-600/40 bg-marca-50 p-3 print:hidden"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="t-armados" className="font-semibold">
          Cobros armados
          {propuestas.length > 0 ? ` (${propuestas.length})` : ""}
        </h3>
        {opera && propuestas.length > 1 && (
          <Accion
            accion={conciliarArmados}
            ocultos={{
              extracto,
              cobros: propuestas.map((x) => x.cobro.id).join(","),
            }}
            texto={`Conciliar los ${propuestas.length}`}
            titulo={`Conciliar los ${propuestas.length} cobros armados`}
            descripcion={`Suman ${pesos(sumar(propuestas.map((x) => x.cobro.importe)))}. Cada uno queda conciliado con sus depósitos, también los de otros meses. Se puede deshacer uno por uno.`}
            textoConfirmar="Conciliar"
            variante="exito"
          />
        )}
      </div>
      {propuestas.length > 0 && (
        <>
          <p className="mt-1 text-xs text-suave">
            El libro los carga en un solo importe y el banco los acredita en
            partes: el débito primero y el crédito casi un mes después. Cada
            uno tiene una sola combinación de depósitos que da su importe.
          </p>
          <ul className="mt-2 max-h-[32rem] space-y-2 overflow-y-auto">
            {propuestas.map((x) => (
              <li
                key={x.cobro.id}
                aria-label={`Cobro de ${x.canal} del ${fechaCalendario(x.cobro.fecha)} por ${pesos(x.cobro.importe)}`}
                className="rounded-md border border-borde bg-white p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p className="min-w-0 break-words">
                    <span className="font-medium">
                      Libro: {nombre(x.cobro)}
                    </span>
                    <span className="block font-semibold">
                      {pesos(x.cobro.importe)}
                    </span>
                  </p>
                  {opera && (
                    <Accion
                      accion={conciliarArmados}
                      ocultos={{ extracto, cobros: x.cobro.id }}
                      texto="Conciliar"
                      accesible={`el cobro del ${fechaCalendario(x.cobro.fecha)} por ${pesos(x.cobro.importe)}`}
                      titulo="Conciliar el cobro con sus depósitos"
                      descripcion={`${pesos(x.cobro.importe)} del libro con ${x.partes.length} depósitos del banco que suman ${pesos(sumar(x.partes.map((p) => p.importe)))}. Se puede deshacer.`}
                      textoConfirmar="Conciliar"
                      variante="exito"
                    />
                  )}
                </div>
                <Partes partes={x.partes} desde={desde} />
                {Number(x.diferencia) !== 0 && (
                  <p className="mt-1 text-xs text-suave">
                    Diferencia de {pesos(x.diferencia)} por redondeo: el libro
                    trae este importe sin todos los centavos.
                  </p>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {opera && datos.pide_anterior && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
          <p className="min-w-0 flex-1">
            {datos.depositos_anteriores > 0
              ? `Hay ${datos.depositos_anteriores} depósito(s) tomados del extracto anterior al comienzo del libro.`
              : "Algunos cobros de los primeros días se arman con depósitos anteriores al comienzo del libro."}
          </p>
          <Accion
            accion={subirAnterior}
            ocultos={{ extracto }}
            texto="Subir el extracto anterior"
            titulo="Subir el extracto anterior al comienzo del libro"
            descripcion="Por ejemplo, el de diciembre si el libro empieza en enero. Se toman solo los depósitos de las empresas que liquidan en partes: no crea una conciliación ni cambia ningún saldo. Si lo subís dos veces, no se duplican."
            textoConfirmar="Subir"
          >
            <label
              htmlFor="ant-archivo"
              className="mt-3 block text-sm font-medium"
            >
              Resumen en PDF del Banco San Juan
            </label>
            <CampoArchivo
              id="ant-archivo"
              name="archivo"
              accept=".pdf,application/pdf"
            />
          </Accion>
        </div>
      )}
    </section>
  );
}

/** En el renglón de un depósito: de qué cobro es parte, y el botón para conciliarlo ahí mismo. */
export function ConciliarEnCobro({
  extracto,
  renglon,
  cobro: x,
  opera,
}: {
  extracto: string;
  renglon: string;
  cobro?: PropuestaCobroApi;
  opera: boolean;
}) {
  if (!x) return null;
  const otros = x.partes.filter((p) => p.id !== renglon);
  const total = pesos(sumar(otros.map((p) => p.importe)));
  return (
    <>
      <span className="block text-xs">
        Libro: {nombre(x.cobro)} por {pesos(x.cobro.importe)}
        {otros.length > 0 &&
          `, junto con ${otros.length === 1 ? "otro depósito" : `otros ${otros.length} depósitos`} por ${total}`}
        .
      </span>
      {opera && (
        <span className="block print:hidden">
          <Accion
            accion={conciliarArmados}
            ocultos={{ extracto, cobros: x.cobro.id }}
            texto="Conciliar con ese cobro"
            accesible={`del ${fechaCalendario(x.cobro.fecha)} por ${pesos(x.cobro.importe)}`}
            titulo="Conciliar el cobro con sus depósitos"
            descripcion={`${pesos(x.cobro.importe)} del libro con ${x.partes.length} depósitos del banco. Se puede deshacer.`}
            textoConfirmar="Conciliar"
            variante="exito"
          >
            <Partes partes={x.partes} desde="" />
          </Accion>
        </span>
      )}
    </>
  );
}

/** Un ingreso del libro que el banco no tiene porque se cargó dos veces. */
export function MarcarRepetido({
  extracto,
  m,
  igual,
}: {
  extracto: string;
  m: MovimientoApi;
  igual?: ArmadosApi["repetidos"][number];
}) {
  if (!igual) return null;
  return (
    <span className="mt-1 block print:hidden">
      <span className="mb-1 block text-xs text-amber-900">
        {igual.canal ? "Puede estar cargado dos veces: hay" : "Hay"} otro igual
        en el libro: {nombre(igual.otro)}.
      </span>
      <Accion
        accion={marcarRepetido}
        ocultos={{ extracto, movimiento: m.id }}
        texto="Cargado dos veces"
        accesible={`${m.concepto} ${m.comprobante}`}
        titulo="Cargado dos veces"
        descripcion={`${nombre(m)} por ${pesos(m.importe)} pasa a Tesorería → Diferencias como error de carga. No se borra del libro: desde Diferencias se hace la contrapartida. Se puede deshacer.`}
        textoConfirmar="Pasar a Diferencias"
      >
        <p className="mt-3 text-sm">El otro igual: {nombre(igual.otro)}.</p>
        <label
          htmlFor={`rep-${m.id}`}
          className="mt-3 block text-sm font-medium"
        >
          Nota <span className="font-normal text-suave">(opcional)</span>
        </label>
        <input
          id={`rep-${m.id}`}
          name="nota"
          maxLength={150}
          className={CLASE_CAMPO}
        />
      </Accion>
    </span>
  );
}

const TITULOS = {
  cobro: "Cobros con varios depósitos",
  anulacion: "Pagos del libro con su anulación",
  repetido: "Cargados dos veces",
} as const;

/** Lo conciliado que no es un renglón del banco contra un movimiento del libro. */
export function Apartados({
  extracto,
  desde,
  lista,
}: {
  extracto: string;
  desde: string;
  lista: ApartadoApi[];
}) {
  const clases = (["cobro", "anulacion", "repetido"] as const).filter((e) =>
    lista.some((x) => x.especie === e),
  );
  if (clases.length === 0) return null;
  return (
    <section aria-labelledby="t-apartados" className="space-y-2">
      <h3 id="t-apartados" className="font-semibold">
        También conciliado
      </h3>
      {clases.map((especie) => {
        const items = lista.filter((x) => x.especie === especie);
        return (
          <details key={especie} className="rounded-md border border-borde">
            <summary className="cursor-pointer px-3 py-2 font-medium">
              {TITULOS[especie]} ({items.length})
            </summary>
            <ul className="divide-y divide-borde border-t border-borde">
              {items.map((x) => {
                const m = x.movimientos[0];
                return (
                  <li
                    key={x.grupo_id}
                    className="flex flex-wrap items-start justify-between gap-2 px-3 py-2"
                  >
                    <div className="min-w-0 flex-1">
                      {x.movimientos.map((y) => (
                        <p
                          key={y.id}
                          className="flex justify-between gap-2 text-xs"
                        >
                          <span className="min-w-0 break-words">
                            Libro: {nombre(y)}
                          </span>
                          <span className="whitespace-nowrap">
                            {pesos(y.importe_con_signo)}
                          </span>
                        </p>
                      ))}
                      <Partes partes={x.partes} desde={desde} />
                      <p className="mt-1 text-xs text-suave">
                        {x.automatico
                          ? "Automático"
                          : `Por ${x.conciliado_por}`}
                        {x.nota ? ` · ${x.nota}` : ""}
                        {especie === "repetido" &&
                          (x.revisado ? (
                            " · Contrapartida hecha"
                          ) : (
                            <>
                              {" · "}
                              <Link
                                href="/tesoreria/diferencias"
                                className="underline"
                              >
                                Hacer la contrapartida en Diferencias
                              </Link>
                            </>
                          ))}
                      </p>
                    </div>
                    {x.deshacible && (
                      <span className="print:hidden">
                        <Accion
                          accion={deshacerApartado}
                          ocultos={{ extracto, grupo: x.grupo_id }}
                          texto="Deshacer"
                          accesible={
                            m ? `${m.concepto} ${pesos(m.importe)}` : undefined
                          }
                          titulo="Deshacer"
                          descripcion={
                            especie === "cobro"
                              ? "El cobro y todos sus depósitos, también los de otros meses, quedan sin conciliar."
                              : "Queda sin conciliar otra vez."
                          }
                          textoConfirmar="Deshacer"
                        />
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          </details>
        );
      })}
    </section>
  );
}
