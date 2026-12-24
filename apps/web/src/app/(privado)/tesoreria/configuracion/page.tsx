import type { Metadata } from "next";
import Link from "next/link";

import { llamarApi } from "@/lib/api";
import { nombreOficina } from "@/lib/expedientes";
import { pesos } from "@/lib/presupuesto";
import {
  porGrupo,
  porcentajeTexto,
  type CanalesApi,
  type CorreoConfigApi,
  type ItemCajaApi,
  type VinculosApi,
} from "@/lib/bancos";
import {
  type CuentaApi,
  type NumeracionTesoreriaApi,
  type TipoRetencionApi,
} from "@/lib/tesoreria";

import { oficinas } from "../../compras/datos";
import {
  EditarConfiguracion,
  EditarNumero,
  FormularioCuenta,
} from "../Ajustes";
import { ConfigurarCorreo, ProbarCorreo } from "../FormulariosCorreo";
import { ListaRetenciones } from "../ListaRetenciones";
import {
  FijarRecibo,
  FormularioCaja,
  FormularioCanal,
  FormularioConcepto,
  FormularioPosnet,
  Tolerancia,
  VincularCuentasContables,
} from "../FormulariosFondos";
import { accesoBancos, accesoCaja, accesoTesoreria, leer } from "../datos";
import { fechaHora } from "@/lib/fechas";

export const metadata: Metadata = { title: "Configuración de Tesorería" };

export default async function Configuracion() {
  const resultado = await accesoTesoreria();
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  if (!(acceso.administra || acceso.es_contaduria)) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        La configuración la ven Tesorería, Contaduría y los administradores.
      </p>
    );
  }
  const [
    todas,
    tipos,
    cuentas,
    numeracion,
    bancos,
    caja,
    cajas,
    conceptos,
    posnets,
    vinculos,
    canales,
    correo,
    rubros,
  ] = await Promise.all([
    oficinas(),
    llamarApi<TipoRetencionApi[]>("/api/v1/tesoreria/retenciones/tipos").catch(
      () => null,
    ),
    llamarApi<CuentaApi[]>("/api/v1/tesoreria/cuentas").catch(() => null),
    llamarApi<NumeracionTesoreriaApi>(
      `/api/v1/tesoreria/numeracion?anio=${acceso.anio}`,
    ).catch(() => null),
    accesoBancos(),
    accesoCaja(),
    leer<ItemCajaApi[]>(
      "/api/v1/caja/configuracion/cajas",
      "No pudimos cargar las cajas.",
    ),
    leer<ItemCajaApi[]>(
      "/api/v1/caja/configuracion/conceptos",
      "No pudimos cargar los conceptos de cobro.",
    ),
    leer<ItemCajaApi[]>(
      "/api/v1/caja/configuracion/posnets",
      "No pudimos cargar los posnet.",
    ),
    leer<VinculosApi>(
      "/api/v1/bancos/vinculos-contables",
      "No pudimos cargar las cuentas contables.",
    ),
    leer<CanalesApi>(
      "/api/v1/bancos/canales",
      "No pudimos cargar los canales de recaudación.",
    ),
    leer<CorreoConfigApi>(
      "/api/v1/bancos/correo/config",
      "No pudimos cargar el correo de liquidaciones.",
    ),
    llamarApi<Record<string, string>>(
      "/api/v1/caja/configuracion/rubros-rentas",
    ).catch(() => null),
  ]);
  const anioCaja = caja.ok ? Number(caja.datos.hoy.slice(0, 4)) : acceso.anio;
  return (
    <div className="space-y-5">
      <section
        aria-labelledby="t-numeros"
        className="rounded-lg border border-borde bg-white p-4"
      >
        <h2 id="t-numeros" className="font-semibold">
          Numeración {acceso.anio}
        </h2>
        <p className="mt-1 text-sm text-suave">
          Para seguir la numeración que se usa hoy (por ejemplo, la orden de
          pago 4487). La intervención concomitante usa la misma numeración que
          la preventiva: se fija en Gasto → Configuración.
        </p>
        {numeracion ? (
          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
            <div className="flex items-center justify-between gap-2 rounded-md border border-borde p-3">
              <div>
                <dt className="text-suave">Próxima orden de pago</dt>
                <dd className="text-lg font-medium">
                  n.º {numeracion.orden_pago}
                </dd>
              </div>
              {(acceso.es_contaduria || acceso.configura) && (
                <EditarNumero
                  tipo="orden_pago"
                  anio={acceso.anio}
                  proximo={numeracion.orden_pago}
                />
              )}
            </div>
            <div className="flex items-center justify-between gap-2 rounded-md border border-borde p-3">
              <div>
                <dt className="text-suave">Próximo certificado de retención</dt>
                <dd className="text-lg font-medium">
                  n.º {numeracion.certificado}
                </dd>
              </div>
              {acceso.administra && (
                <EditarNumero
                  tipo="certificado"
                  anio={acceso.anio}
                  proximo={numeracion.certificado}
                />
              )}
            </div>
          </dl>
        ) : (
          <p role="alert" className="mt-3 text-sm text-error">
            No pudimos cargar la numeración.
          </p>
        )}
      </section>

      <ListaRetenciones tipos={tipos} acceso={acceso} />

      {acceso.administra && (
        <>
          <section
            aria-labelledby="t-cuentas"
            className="rounded-lg border border-borde bg-white p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="t-cuentas" className="font-semibold">
                Cuentas del municipio para pagar
              </h2>
              <FormularioCuenta />
            </div>
            {cuentas === null ? (
              <p role="alert" className="mt-3 text-sm text-error">
                No pudimos cargar las cuentas.
              </p>
            ) : cuentas.length === 0 ? (
              <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                Todavía no hay cuentas: sin al menos una, Tesorería no puede
                registrar pagos.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-borde rounded-md border border-borde">
                {cuentas.map((c) => (
                  <li
                    key={c.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm"
                  >
                    <span>
                      <span className="block font-medium">
                        {c.banco} n.º {c.numero}
                        {!c.activa && (
                          <span className="ml-2 text-xs font-normal text-suave">
                            (dada de baja)
                          </span>
                        )}
                      </span>
                      {c.denominacion && (
                        <span className="block text-xs text-suave">
                          {c.denominacion}
                        </span>
                      )}
                    </span>
                    <FormularioCuenta cuenta={c} />
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section
            aria-labelledby="t-caja"
            className="rounded-lg border border-borde bg-white p-4"
          >
            <h2 id="t-caja" className="font-semibold">
              Caja
            </h2>
            <p className="mt-1 text-sm text-suave">
              Las cajas donde se cobra y los conceptos que se cobran (por
              ejemplo, «Tasa de comercio» o «Derecho de cementerio») y los posnet
              para cobrar con tarjeta. Lo que se da de baja deja de ofrecerse,
              pero sigue en los recibos ya hechos.
            </p>
            <div className="mt-3 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-md border border-borde p-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-medium">Cajas</h3>
                  <FormularioCaja />
                </div>
                {!cajas.ok ? (
                  <p role="alert" className="mt-2 text-sm text-error">
                    {cajas.mensaje}
                  </p>
                ) : cajas.datos.length === 0 ? (
                  <p className="mt-2 text-sm text-amber-900">
                    Todavía no hay cajas: sin una, no se puede cobrar.
                  </p>
                ) : (
                  <ul className="mt-2 divide-y divide-borde text-sm">
                    {cajas.datos.map((c) => (
                      <li
                        key={c.id}
                        className="flex items-center justify-between gap-2 py-1.5"
                      >
                        <span>
                          {c.nombre}
                          {!c.activo && (
                            <span className="ml-2 text-xs text-suave">
                              (dada de baja)
                            </span>
                          )}
                        </span>
                        <FormularioCaja caja={c} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="rounded-md border border-borde p-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-medium">Conceptos de cobro</h3>
                  <FormularioConcepto rubros={rubros} />
                </div>
                {!conceptos.ok ? (
                  <p role="alert" className="mt-2 text-sm text-error">
                    {conceptos.mensaje}
                  </p>
                ) : conceptos.datos.length === 0 ? (
                  <p className="mt-2 text-sm text-amber-900">
                    Todavía no hay conceptos: sin uno, no se puede cobrar.
                  </p>
                ) : (
                  <ul className="mt-2 divide-y divide-borde text-sm">
                    {conceptos.datos.map((c) => (
                      <li
                        key={c.id}
                        className="flex items-center justify-between gap-2 py-1.5"
                      >
                        <span>
                          {c.nombre}
                          {c.codigo_boleta && (
                            <span className="ml-2 text-xs text-suave">
                              (boleta {c.codigo_boleta})
                            </span>
                          )}
                          {c.importe_boleta && (
                            <span className="ml-2 text-xs text-suave">
                              (boleta de {pesos(c.importe_boleta)})
                            </span>
                          )}
                          {!c.activo && (
                            <span className="ml-2 text-xs text-suave">
                              (dado de baja)
                            </span>
                          )}
                          {rubros && Boolean(c.rubros?.length) && (
                            <span className="block text-xs text-suave">
                              Aranceles:{" "}
                              {c.rubros?.map((g) => rubros[g] ?? g).join(", ")}
                            </span>
                          )}
                        </span>
                        <FormularioConcepto concepto={c} rubros={rubros} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="rounded-md border border-borde p-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-medium">Posnet</h3>
                  <FormularioPosnet />
                </div>
                {!posnets.ok ? (
                  <p role="alert" className="mt-2 text-sm text-error">
                    {posnets.mensaje}
                  </p>
                ) : posnets.datos.length === 0 ? (
                  <p className="mt-2 text-sm text-amber-900">
                    Todavía no hay posnet: sin uno, no se puede cobrar con
                    tarjeta.
                  </p>
                ) : (
                  <ul className="mt-2 divide-y divide-borde text-sm">
                    {posnets.datos.map((p) => (
                      <li
                        key={p.id}
                        className="flex items-center justify-between gap-2 py-1.5"
                      >
                        <span>
                          {p.nombre}
                          {!p.activo && (
                            <span className="ml-2 text-xs text-suave">
                              (dado de baja)
                            </span>
                          )}
                        </span>
                        <FormularioPosnet posnet={p} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="rounded-md border border-borde p-3 text-sm">
                <h3 className="font-medium">
                  Numeración de recibos {anioCaja}
                </h3>
                {caja.ok ? (
                  <div className="mt-2 flex items-center justify-between gap-2">
                    <p>
                      Próximo recibo:{" "}
                      <span className="text-lg font-medium">
                        n.º {caja.datos.proximo_recibo}
                      </span>
                    </p>
                    <FijarRecibo
                      anio={anioCaja}
                      proximo={caja.datos.proximo_recibo}
                    />
                  </div>
                ) : (
                  <p role="alert" className="mt-2 text-error">
                    {caja.mensaje}
                  </p>
                )}
              </div>
            </div>
          </section>

          <section
            aria-labelledby="t-conciliacion"
            className="rounded-lg border border-borde bg-white p-4"
          >
            <h2 id="t-conciliacion" className="font-semibold">
              Conciliación bancaria
            </h2>
            {bancos.ok ? (
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
                <p>
                  Al conciliar solo, se aparea un renglón del extracto con un
                  movimiento del libro del mismo importe si sus fechas difieren
                  hasta <strong>{bancos.datos.tolerancia_dias} días</strong>.
                  Propone además las parejas casi iguales del mismo día con una
                  diferencia de hasta{" "}
                  <strong>{pesos(bancos.datos.tolerancia_importe)}</strong>.
                </p>
                <Tolerancia
                  dias={bancos.datos.tolerancia_dias}
                  importe={bancos.datos.tolerancia_importe}
                />
              </div>
            ) : (
              <p role="alert" className="mt-2 text-sm text-error">
                {bancos.mensaje}
              </p>
            )}
          </section>

          <section
            aria-labelledby="t-canales"
            className="rounded-lg border border-borde bg-white p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="t-canales" className="font-semibold">
                Canales de recaudación
              </h2>
              {canales.ok && canales.datos.puede_editar && (
                <FormularioCanal acredita={canales.datos.acredita} />
              )}
            </div>
            <p className="mt-1 text-sm text-suave">
              Con estas frases la conciliación reconoce por dónde entró cada
              cobro y registra de una vez la recaudación y sus comisiones. Los
              canales cargados de fábrica salen de los extractos del Banco San
              Juan (cuenta 640) de 2026: revisalos. Sus cuentas contables se
              vinculan abajo, en «Cuentas contables».
            </p>
            {!canales.ok ? (
              <p role="alert" className="mt-2 text-sm text-error">
                {canales.mensaje}
              </p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[40rem] text-sm">
                  <caption className="sr-only">Canales de recaudación</caption>
                  <thead className="bg-fondo text-left">
                    <tr>
                      <th scope="col" className="px-2 py-1.5">
                        Canal
                      </th>
                      <th scope="col" className="px-2 py-1.5">
                        Cobro en el extracto
                      </th>
                      <th scope="col" className="px-2 py-1.5">
                        Comisión en el extracto
                      </th>
                      <th scope="col" className="px-2 py-1.5">
                        Cobro en el libro
                      </th>
                      <th scope="col" className="px-2 py-1.5">
                        El banco acredita
                      </th>
                      <th scope="col" className="px-2 py-1.5">
                        <span className="sr-only">Acciones</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-borde">
                    {canales.datos.canales.map((c) => (
                      <tr key={c.id} className={c.activo ? "" : "text-suave"}>
                        <td className="px-2 py-1.5 align-top">
                          {c.nombre}
                          {!c.activo && (
                            <span className="block text-xs">Dado de baja</span>
                          )}
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          {c.frases_credito}
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          {c.frases_comision || "—"}
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          {c.frases_libro || "—"}
                        </td>
                        <td className="px-2 py-1.5 align-top">
                          {c.acredita === "neto" ? "El neto" : "El total"}
                          {c.acredita === "neto" && (
                            <span className="block text-xs text-suave">
                              {c.porcentaje
                                ? `Descuenta ${porcentajeTexto(c.porcentaje)} %`
                                : "Sin porcentaje"}
                            </span>
                          )}
                          {c.tasas_comision && (
                            <span className="block text-xs text-suave">
                              Comisión aparte: {c.tasas_comision} %
                            </span>
                          )}
                        </td>
                        <td className="px-2 py-1.5 text-right align-top">
                          {canales.datos.puede_editar && (
                            <FormularioCanal
                              canal={c}
                              acredita={canales.datos.acredita}
                            />
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section
            aria-labelledby="t-correo"
            id="t-correo"
            className="rounded-lg border border-borde bg-white p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-semibold">Correo de liquidaciones</h2>
              {correo.ok && correo.datos.administra && (
                <div className="flex flex-wrap gap-2">
                  {correo.datos.servidor && correo.datos.tiene_clave && (
                    <ProbarCorreo />
                  )}
                  <ConfigurarCorreo config={correo.datos} />
                </div>
              )}
            </div>
            <p className="mt-1 text-sm text-suave">
              El correo donde llegan las liquidaciones (por ejemplo, las de
              Pago Fácil). 1908 lo lee todos los días a la hora indicada y deja
              los correos en{" "}
              <Link href="/tesoreria/correo" className="underline">
                Liquidaciones por correo
              </Link>{" "}
              para revisar. Solo lee: no borra ni marca nada.
            </p>
            {!correo.ok ? (
              <p role="alert" className="mt-2 text-sm text-error">
                {correo.mensaje}
              </p>
            ) : (
              <>
                {!correo.datos.hay_clave_servidor && (
                  <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                    El servidor todavía no tiene la clave para guardar
                    contraseñas cifradas: pedile al administrador del sistema
                    que la cargue (MUNICIPAL_CIFRADO_CLAVE). Hasta entonces no
                    se puede guardar la contraseña del correo.
                  </p>
                )}
                {correo.datos.servidor ? (
                  <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-4">
                    <div>
                      <dt className="text-suave">Correo</dt>
                      <dd className="break-words">
                        {correo.datos.usuario} en {correo.datos.servidor}:
                        {correo.datos.puerto}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-suave">Contraseña</dt>
                      <dd
                        className={
                          correo.datos.tiene_clave ? "" : "text-amber-900"
                        }
                      >
                        {correo.datos.tiene_clave
                          ? "Guardada (cifrada)"
                          : "Falta cargarla"}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-suave">Lectura diaria</dt>
                      <dd>
                        {correo.datos.activo
                          ? `Prendida, a las ${correo.datos.hora}`
                          : "Apagada"}
                        {correo.datos.activo && !correo.datos.programada && (
                          <span className="block text-xs text-amber-900">
                            El servidor todavía no tiene activada la lectura
                            programada (MUNICIPAL_CORREO_LECTURA_PROGRAMADA).
                          </span>
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-suave">Carpetas</dt>
                      <dd className="break-words">
                        {correo.datos.carpetas.join(" · ")}
                      </dd>
                    </div>
                    <div className="sm:col-span-4">
                      <dt className="text-suave">Frases</dt>
                      <dd className="break-words">
                        {correo.datos.frases.length > 0
                          ? correo.datos.frases.join(" · ")
                          : "Ninguna: se toman todos los correos de las carpetas"}
                      </dd>
                    </div>
                    {correo.datos.ultima_lectura_en && (
                      <div className="sm:col-span-4">
                        <dt className="text-suave">Última lectura</dt>
                        <dd
                          className={
                            correo.datos.ultimo_ok === false ? "text-error" : ""
                          }
                        >
                          {fechaHora(correo.datos.ultima_lectura_en)}:{" "}
                          {correo.datos.ultimo_resultado}
                        </dd>
                      </div>
                    )}
                  </dl>
                ) : (
                  <p className="mt-3 text-sm text-amber-900">
                    Todavía no está configurado.
                  </p>
                )}
              </>
            )}
          </section>

          <section
            aria-labelledby="t-datos"
            className="rounded-lg border border-borde bg-white p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="t-datos" className="font-semibold">
                Tesorería y agente de retención
              </h2>
              <EditarConfiguracion acceso={acceso} oficinas={todas} />
            </div>
            <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-suave">Oficina que paga</dt>
                <dd>{nombreOficina(todas, acceso.oficina_tesoreria)}</dd>
              </div>
              <div>
                <dt className="text-suave">CUIT del municipio</dt>
                <dd>
                  {acceso.cuit_agente || (
                    <span className="text-amber-900">Falta cargarlo</span>
                  )}
                </dd>
              </div>
              <div>
                <dt className="text-suave">N.º de agente en Rentas</dt>
                <dd>{acceso.inscripcion_agente || "—"}</dd>
              </div>
            </dl>
          </section>
        </>
      )}

      <section
        aria-labelledby="t-contables"
        className="rounded-lg border border-borde bg-white p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="t-contables" className="font-semibold">
            Cuentas contables
          </h2>
          {vinculos.ok &&
            vinculos.datos.puede_editar &&
            vinculos.datos.cuentas.length > 0 && (
              <VincularCuentasContables vinculos={vinculos.datos} />
            )}
        </div>
        <p className="mt-1 text-sm text-suave">
          La cuenta de cada cuenta bancaria, la contrapartida de cada tipo de
          movimiento y la de cada retención: una cuenta patrimonial o una
          partida de recursos o de gastos. Con esto cada conciliación propone
          sus asientos. Las transferencias entre cuentas del municipio usan la
          cuenta contable de cada banco.
        </p>
        {!vinculos.ok ? (
          <p role="alert" className="mt-3 text-sm text-error">
            {vinculos.mensaje}
          </p>
        ) : (
          <>
            {vinculos.datos.cuentas.length === 0 && (
              <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                Todavía no hay cuentas patrimoniales imputables ni partidas
                activas para elegir. Las cuentas patrimoniales se cargan con una
                planilla en{" "}
                <Link
                  href="/contabilidad/cuentas-patrimoniales"
                  className="underline"
                >
                  Contabilidad → Cuentas patrimoniales
                </Link>
                .
              </p>
            )}
            <div className="mt-3 grid gap-4 md:grid-cols-3">
              {porGrupo(vinculos.datos.filas).map(([grupo, filas]) => (
                <div key={grupo} className="rounded-md border border-borde p-3">
                  <h3 className="text-sm font-medium">{grupo}</h3>
                  {filas.length === 0 ? (
                    <p className="mt-2 text-sm text-suave">
                      No hay ninguna cargada.
                    </p>
                  ) : (
                    <ul className="mt-2 divide-y divide-borde text-sm">
                      {filas.map((f) => (
                        <li key={f.clave} className="py-1.5">
                          <span className="block">{f.nombre}</span>
                          <span
                            className={`block text-xs ${f.cuenta ? "text-suave" : "text-amber-900"}`}
                          >
                            {f.cuenta
                              ? `${f.cuenta.codigo} ${f.cuenta.nombre}`
                              : "Sin vincular"}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
