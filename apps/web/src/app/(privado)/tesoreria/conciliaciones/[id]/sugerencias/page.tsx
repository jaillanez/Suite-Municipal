import type { Metadata } from "next";
import Link from "next/link";

import type { GrupoSugeridoApi, SugerenciasApi } from "@/lib/bancos";
import { negar, nombrePeriodo, sumar } from "@/lib/bancos";
import { fechaCalendario } from "@/lib/fechas";
import { pesos } from "@/lib/presupuesto";

import { Accion } from "../../../../presupuesto/Accion";
import {
  conciliarArmados,
  conciliarAutomatico,
  conciliarConAjuste,
  conciliarGrupo,
} from "../../../acciones-fondos";
import { leer } from "../../../datos";
import { CerrarConciliacion } from "../../../FormulariosFondos";
import { MarcarRepetido } from "../CobrosArmados";
import { Paginado } from "./Paginado";

export const metadata: Metadata = { title: "Sugerencias para cerrar" };

const sinSigno = (x: string) => pesos(x.replace(/^-/, ""));

/** Los dos lados de una sugerencia. */
function Lados({ g }: { g: GrupoSugeridoApi }) {
  const lado = (
    titulo: string,
    items: {
      id: string;
      fecha: string;
      concepto: string;
      comprobante: string;
      valor: string;
    }[],
  ) => (
    <div className="min-w-0">
      <p className="font-medium">{titulo}</p>
      <ul className="divide-y divide-borde">
        {items.map((x) => (
          <li key={x.id} className="flex justify-between gap-3 py-1">
            <span className="min-w-0 break-words">
              {fechaCalendario(x.fecha)} · {x.concepto}
              {x.comprobante ? ` · ${x.comprobante}` : ""}
            </span>
            <span className="whitespace-nowrap">{pesos(x.valor)}</span>
          </li>
        ))}
      </ul>
      {items.length > 1 && (
        <p className="flex justify-between gap-3 border-t border-borde pt-1 font-medium">
          <span>Suman</span>
          <span className="whitespace-nowrap">
            {pesos(sumar(items.map((x) => x.valor)))}
          </span>
        </p>
      )}
    </div>
  );
  return (
    <div className="grid gap-x-6 gap-y-3 text-xs md:grid-cols-2">
      {lado(
        "Banco",
        g.renglones.map((r) => ({ ...r, valor: r.importe })),
      )}
      {lado(
        "Libro",
        g.movimientos.map((m) => ({ ...m, valor: m.importe_con_signo })),
      )}
    </div>
  );
}

const clave = (g: GrupoSugeridoApi) =>
  [...g.renglones, ...g.movimientos].map((x) => x.id).join();
const TARJETA = "rounded-md border border-borde bg-white p-3";

/** Qué buscar cuando falta un importe en pesos justos. */
function queFalta(g: GrupoSugeridoApi): string {
  const falta = sinSigno(g.diferencia);
  const banco = sumar(g.renglones.map((r) => r.importe));
  const bancoMayor = Number(g.diferencia) < 0 === Number(banco) < 0;
  const clase = Number(banco) < 0 ? "pago" : "cobro";
  return bancoMayor
    ? `En el libro faltan ${falta}: buscá un ${clase} de ese importe sin cargar, o cargado con otro importe.`
    : `El libro tiene ${falta} de más: buscá si algún importe se cargó mal.`;
}

export default async function Sugerencias({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const r = await leer<SugerenciasApi>(
    `/api/v1/bancos/conciliaciones/${encodeURIComponent(id)}/sugerencias`,
    "No pudimos armar las sugerencias.",
  );
  const volver = (
    <p>
      <Link
        href={`/tesoreria/conciliaciones/${encodeURIComponent(id)}`}
        className="text-sm text-marca-700 underline"
      >
        Volver a la conciliación
      </Link>
    </p>
  );
  if (!r.ok) {
    return (
      <div className="space-y-4">
        {volver}
        <p
          role="alert"
          className="rounded-md border border-borde bg-white p-4 text-error"
        >
          {r.mensaje}
        </p>
      </div>
    );
  }
  const d = r.datos;
  const marcar = d.iguales.filter((x) => x.marcar);
  const noMarcar = d.iguales.filter((x) => !x.marcar);

  const pasos: {
    titulo: string;
    resumen: string;
    contenido: React.ReactNode;
  }[] = [];
  if (d.armados.length > 0) {
    const total = pesos(sumar(d.armados.map((x) => x.cobro.importe)));
    pasos.push({
      titulo: "Conciliá los cobros armados",
      resumen: `${d.armados.length} cobro(s) por ${total}`,
      contenido: (
        <>
          <p>
            El banco los acreditó en varios depósitos y el sistema ya encontró
            cuáles son. Podés revisarlos uno por uno en la conciliación.
          </p>
          {d.opera && (
            <div className="mt-3">
              <Accion
                accion={conciliarArmados}
                ocultos={{
                  extracto: id,
                  cobros: d.armados.map((x) => x.cobro.id).join(","),
                }}
                texto={
                  d.armados.length === 1
                    ? "Conciliar el cobro"
                    : `Conciliar los ${d.armados.length} cobros`
                }
                titulo="Conciliar los cobros armados"
                descripcion={`Suman ${total}. Cada uno queda conciliado con sus depósitos, también los de otros meses. Se puede deshacer uno por uno.`}
                textoConfirmar="Conciliar"
                variante="exito"
              />
            </div>
          )}
        </>
      ),
    });
  }
  if (d.automatico > 0) {
    pasos.push({
      titulo: "Tocá «Conciliar automáticamente»",
      resumen: `Resuelve al menos ${d.automatico} renglón(es)`,
      contenido: (
        <>
          <p>
            Hay renglones con un solo movimiento posible en el libro. También
            concilia las comisiones y los pagos anulados.
          </p>
          {d.opera && (
            <div className="mt-3">
              <Accion
                accion={conciliarAutomatico}
                ocultos={{ extracto: id }}
                texto="Conciliar automáticamente"
                titulo="Conciliar automáticamente"
                descripcion="Hace de una vez todo lo que no deja dudas. Se puede deshacer renglón por renglón."
                textoConfirmar="Conciliar"
                variante="exito"
              />
            </div>
          )}
        </>
      ),
    });
  }
  if (d.grupos.length > 0) {
    pasos.push({
      titulo: "Revisá los grupos que suman justo",
      resumen: `${d.grupos.length} grupo(s), del más grande al más chico`,
      contenido: (
        <>
          <p>
            Un importe de un lado es la suma exacta de varios del otro, con
            fechas pegadas y una sola combinación posible. Puede ser
            casualidad, sobre todo en los importes chicos: mirá los conceptos
            antes de confirmar.
          </p>
          <Paginado nombre="grupos">
            {d.grupos.map((g) => (
              <li key={clave(g)} className={TARJETA}>
                <Lados g={g} />
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs text-suave">
                    {g.mismo_nombre
                      ? "El banco y el libro nombran a la misma persona o empresa."
                      : "Coinciden el importe y la fecha."}
                  </span>
                  {d.opera && (
                    <Accion
                      accion={conciliarGrupo}
                      ocultos={{ extracto: id }}
                      texto="Conciliar este grupo"
                      accesible={`por ${pesos(sumar(g.renglones.map((x) => x.importe)))}`}
                      titulo="Conciliar el grupo"
                      descripcion="Los dos lados suman lo mismo. Se puede deshacer."
                      textoConfirmar="Conciliar"
                      variante="exito"
                      ancho="52rem"
                    >
                      {g.renglones.map((x) => (
                        <input
                          key={x.id}
                          type="hidden"
                          name="renglon_grupo"
                          value={x.id}
                        />
                      ))}
                      {g.movimientos.map((x) => (
                        <input
                          key={x.id}
                          type="hidden"
                          name="movimiento_grupo"
                          value={x.id}
                        />
                      ))}
                      <div className="mt-3">
                        <Lados g={g} />
                      </div>
                    </Accion>
                  )}
                </div>
              </li>
            ))}
          </Paginado>
        </>
      ),
    });
  }
  if (d.casi_iguales.length > 0) {
    pasos.push({
      titulo: "Conciliá los que difieren en centavos",
      resumen: `${d.casi_iguales.length} pareja(s)`,
      contenido: (
        <>
          <p>
            Son el mismo importe con una diferencia mínima. Al conciliarlos, la
            diferencia se registra en el libro como ajuste.
          </p>
          <Paginado nombre="parejas">
            {d.casi_iguales.map((g) => (
              <li key={clave(g)} className={TARJETA}>
                <Lados g={g} />
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs text-suave">
                    Diferencia de {sinSigno(g.diferencia)}.
                  </span>
                  {d.opera && (
                    <Accion
                      accion={conciliarConAjuste}
                      ocultos={{
                        extracto: id,
                        renglon: g.renglones[0]?.id ?? "",
                        movimiento: g.movimientos[0]?.id ?? "",
                      }}
                      texto="Conciliar con ajuste"
                      accesible={`por ${pesos(sumar(g.renglones.map((x) => x.importe)))}`}
                      titulo="Conciliar con ajuste"
                      descripcion={`La diferencia de ${sinSigno(g.diferencia)} se registra en el libro como ajuste. Si después lo deshacés, el ajuste se anula.`}
                      textoConfirmar="Conciliar"
                      variante="exito"
                    />
                  )}
                </div>
              </li>
            ))}
          </Paginado>
        </>
      ),
    });
  }
  if (d.iguales.length > 0) {
    pasos.push({
      titulo: "Revisá los cobros que están dos veces en el libro",
      resumen:
        marcar.length === 0
          ? "Ninguno para marcar"
          : `${marcar.length} para marcar`,
      contenido: (
        <Paginado nombre="cobros iguales">
          {[...marcar, ...noMarcar].map((x) => (
            <li key={x.movimiento.id} className={TARJETA}>
              <p>
                Libro: {fechaCalendario(x.movimiento.fecha)} ·{" "}
                {x.movimiento.concepto}
                {x.movimiento.comprobante
                  ? ` · ${x.movimiento.comprobante}`
                  : ""}{" "}
                · <strong>{pesos(x.movimiento.importe)}</strong>
              </p>
              {x.marcar ? (
                <>
                  <p className="mt-1 text-xs text-suave">
                    {x.en_banco === 0
                      ? "En el banco no hay un depósito suelto de ese importe. Si ninguno lo explica, está cargado de más."
                      : "En el banco hay un solo depósito de ese importe: el segundo parece cargado de más."}
                  </p>
                  {d.opera && (
                    <MarcarRepetido
                      extracto={id}
                      m={x.movimiento}
                      igual={{
                        movimiento_id: x.movimiento.id,
                        otro: x.otro,
                        canal: true,
                      }}
                    />
                  )}
                </>
              ) : (
                <p className="mt-1 text-xs text-amber-900">
                  <strong>No lo marques como repetido.</strong>{" "}
                  {x.en_banco >= 2
                    ? `El banco tiene ${x.en_banco} depósitos de ese importe cerca de esa fecha.`
                    : "El banco acreditó los dos: entran en lo que ya se puede conciliar."}
                </p>
              )}
            </li>
          ))}
        </Paginado>
      ),
    });
  }
  if (d.faltantes.length > 0) {
    pasos.push({
      titulo: "Buscá lo que falta en estos importes grandes",
      resumen: `${d.faltantes.length} para averiguar`,
      contenido: (
        <>
          <p>
            Son casi iguales y la diferencia es en pesos justos. Cuando la
            encuentres, corregila en el libro y conciliá el grupo.
          </p>
          <Paginado nombre="importes para averiguar">
            {d.faltantes.map((g) => (
              <li key={clave(g)} className={TARJETA}>
                <Lados g={g} />
                <p className="mt-3 font-medium text-amber-900">{queFalta(g)}</p>
              </li>
            ))}
          </Paginado>
        </>
      ),
    });
  }
  if (d.resto.length > 0) {
    pasos.push({
      titulo: "Seguí con lo que queda del banco",
      resumen: `${d.resto.reduce((n, x) => n + x.cantidad, 0)} renglón(es) sin una sugerencia`,
      contenido: (
        <Paginado nombre="lo que queda" porPagina={8}>
          {d.resto.map((x) => (
            <li
              key={`${x.nombre}|${x.buscar}|${x.entra}`}
              className="flex flex-wrap items-center justify-between gap-2 border-b border-borde pb-2"
            >
              <span className="min-w-0 flex-1">
                <span className="font-medium">{x.nombre}</span>
                {x.nombre !== x.buscar && (
                  <span className="text-suave"> ({x.buscar})</span>
                )}
                <span className="block text-xs text-suave">
                  {x.cantidad} renglón(es).{" "}
                  {x.canal
                    ? "Usá «Ver el día» para comparar los depósitos con los cobros del libro."
                    : x.entra
                      ? "Buscá el cobro en el libro: puede estar sumado con otros."
                      : "Buscá el pago en el libro: puede tener otra fecha o estar sumado con otros."}
                </span>
              </span>
              <span className="whitespace-nowrap">{pesos(x.importe)}</span>
              <Link
                href={`/tesoreria/conciliaciones/${encodeURIComponent(id)}?${new URLSearchParams({ estado: "sin_conciliar", texto: x.buscar })}`}
                className="text-marca-700 underline"
              >
                Ver<span className="sr-only"> {x.nombre}</span>
              </Link>
            </li>
          ))}
        </Paginado>
      ),
    });
  }
  if (d.comienzo_libro !== null && d.comienzo_banco !== null) {
    pasos.push({
      titulo: "Averiguá la diferencia con la que empezó el libro",
      resumen: `${sinSigno(sumar([d.comienzo_banco, negar(d.comienzo_libro)]))} entre los dos`,
      contenido: (
        <p>
          El libro empezó con {pesos(d.comienzo_libro)} y el banco con{" "}
          {pesos(d.comienzo_banco)}. Aunque concilies todo el período, eso no se
          va solo: hace falta el libro del mes anterior para ver qué movimientos
          lo explican. No corrijas el saldo del libro sin saber de dónde viene.
        </p>
      ),
    });
  }

  return (
    <div className="space-y-5">
      {volver}
      <section
        aria-labelledby="t-sug"
        className="space-y-4 rounded-lg border border-borde bg-white p-5 text-sm"
      >
        <header>
          <h2 id="t-sug" className="text-lg font-semibold">
            Sugerencias para cerrar {nombrePeriodo(d.desde, d.hasta)}
          </h2>
          <p className="text-suave">
            Cuenta {d.cuenta}. Son cuentas sobre lo que está sin conciliar: nada
            se guarda hasta que lo confirmes.
          </p>
        </header>
        {d.cerrado ? (
          <p className="font-medium text-exito">
            Esta conciliación ya está cerrada.
          </p>
        ) : d.listo ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-marca-50 p-3">
            <p className="font-medium">
              Todo está conciliado y la diferencia es cero: ya se puede cerrar.
            </p>
            {d.opera && <CerrarConciliacion extracto={id} />}
          </div>
        ) : (
          <div className="rounded-md bg-fondo p-3">
            <p className="font-medium">Para cerrar falta:</p>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              {d.sueltos > 0 && (
                <li>
                  Conciliar {d.sueltos} renglón(es) del banco. Lo del libro que
                  no esté en el banco puede quedar pendiente para el período
                  siguiente.
                </li>
              )}
              {Number(d.diferencia) !== 0 && (
                <li>
                  Llegar a diferencia cero: hoy es {pesos(d.diferencia)}.
                </li>
              )}
              {!d.extracto_cuadra && (
                <li>
                  Revisar el extracto: el saldo inicial más los renglones no da
                  el saldo final.
                </li>
              )}
              {d.abiertos_antes.map((x) => (
                <li key={x.id}>
                  Cerrar antes{" "}
                  <Link
                    href={`/tesoreria/conciliaciones/${x.id}`}
                    className="text-marca-700 underline"
                  >
                    {nombrePeriodo(x.desde, x.hasta)}
                  </Link>
                  .
                </li>
              ))}
            </ul>
          </div>
        )}
        {pasos.length > 0 && (
          <ol className="space-y-2">
            {pasos.map((x, i) => (
              <li key={x.titulo}>
                <details
                  open={i === 0}
                  className="rounded-md border border-borde"
                >
                  <summary className="cursor-pointer px-3 py-2">
                    <span className="font-medium">
                      {i + 1}. {x.titulo}
                    </span>
                    <span className="ml-2 text-suave">{x.resumen}</span>
                  </summary>
                  <div className="border-t border-borde p-3">{x.contenido}</div>
                </details>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
