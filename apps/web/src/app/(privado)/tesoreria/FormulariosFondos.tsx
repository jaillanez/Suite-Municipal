"use client";

import { useId, useMemo, useState } from "react";

import { CampoArchivo } from "@/components/CampoArchivo";
import { CampoFecha } from "@/components/CampoFecha";
import {
  CLASE_BOTON_PRINCIPAL,
  CLASE_BOTON_SECUNDARIO,
  CLASE_CAMPO,
  Modal,
} from "@/components/Modal";
import {
  aCentavos,
  deCentavos,
  formatearCentavos,
  leerCentavos,
  negar,
  sumar,
  type CuentaBancoApi,
  type BoletaLeidaApi,
  type LiquidacionLeidaApi,
  type ItemCajaApi,
  RAMOS_CONCEPTO,
  type JornadaApi,
  type MovimientoApi,
  type OpcionTipoApi,
  type RenglonApi,
  type VinculosApi,
  type CanalApi,
  type DiaCanalApi,
  type LiquidacionCanalApi,
  TIPOS_CON_CANAL,
  coincideComision,
  comisionEsperada,
  explicarDiferenciaCanal,
  avisoComisionLote,
  porcentajeTexto,
  type ComisionLoteApi,
  proponerCombinacion,
  porGrupo,
  situacionConciliacion,
} from "@/lib/bancos";
import { fechaCalendario } from "@/lib/fechas";
import { centavos } from "@/lib/gasto";
import { aTexto, pesos } from "@/lib/presupuesto";

import { Accion } from "../presupuesto/Accion";
import {
  abrirCaja,
  abrirLibro,
  agregarRenglon,
  anularCobro,
  anularDeposito,
  anularMovimiento,
  cerrarCaja,
  cerrarConciliacion,
  cobrar,
  conciliarAutomatico,
  conciliarConAjuste,
  conciliarElegidos,
  conciliarGrupo,
  corregirSaldoLibro,
  crearConciliacion,
  depositar,
  desvincular,
  editarSaldos,
  fijarBruto,
  fijarRecibo,
  fijarTolerancia,
  guardarVinculos,
  importarLibro,
  guardarCaja,
  guardarConcepto,
  guardarPosnet,
  leerBoleta,
  leerLiquidacion,
  guardarCanal,
  importarRenglones,
  quitarRenglon,
  registrarMovimiento,
  registrarRecaudacion,
  registrarRenglon,
  transferir,
  vincular,
} from "./acciones-fondos";

const ETIQUETA = "mt-4 block text-sm font-medium";
const AYUDA = "mt-1 text-xs text-suave";
const OPCIONAL = <span className="font-normal text-suave">(opcional)</span>;

function nombreCuenta(c: { banco: string; numero: string }): string {
  return `${c.banco} n.º ${c.numero}`;
}

function Campo({
  id,
  nombre,
  etiqueta,
  ayuda,
  opcional = false,
  fecha,
  ...resto
}: {
  id: string;
  nombre: string;
  etiqueta: string;
  ayuda?: string;
  opcional?: boolean;
  /** Campo de fecha (día/mes/año), con sus límites en `aaaa-mm-dd`. */
  fecha?: { inicial?: string; min?: string; max?: string };
} & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        {etiqueta} {opcional && OPCIONAL}
      </label>
      {fecha ? (
        <CampoFecha
          id={id}
          name={nombre}
          required={!opcional}
          aria-describedby={ayuda ? `${id}-ayuda` : undefined}
          className={resto.className ?? CLASE_CAMPO}
          defaultValue={fecha.inicial}
          min={fecha.min}
          max={fecha.max}
        />
      ) : (
        <input
          id={id}
          name={nombre}
          required={!opcional}
          aria-describedby={ayuda ? `${id}-ayuda` : undefined}
          className={CLASE_CAMPO}
          {...resto}
        />
      )}
      {ayuda && (
        <p id={`${id}-ayuda`} className={AYUDA}>
          {ayuda}
        </p>
      )}
    </>
  );
}

function Importe(props: {
  id: string;
  nombre?: string;
  etiqueta?: string;
  ayuda?: string;
  defaultValue?: string;
}) {
  const {
    id,
    nombre = "importe",
    etiqueta = "Importe",
    ayuda,
    defaultValue,
  } = props;
  return (
    <Campo
      id={id}
      nombre={nombre}
      etiqueta={etiqueta}
      ayuda={ayuda}
      inputMode="decimal"
      placeholder="1.234,56"
      defaultValue={defaultValue}
      className={`${CLASE_CAMPO} max-w-56 text-right`}
    />
  );
}

// --- Bancos ------------------------------------------------------------------------------------

export function AbrirLibro({
  cuenta,
  hoy,
}: {
  cuenta: CuentaBancoApi;
  hoy: string;
}) {
  const k = cuenta.id;
  return (
    <Accion
      accion={abrirLibro}
      ocultos={{ cuenta: cuenta.id }}
      texto={cuenta.libro_abierto ? "Corregir saldo inicial" : "Abrir libro"}
      accesible={nombreCuenta(cuenta)}
      titulo={`Saldo inicial: ${nombreCuenta(cuenta)}`}
      descripcion="El saldo que informa el banco al comenzar ese día (el saldo final del día anterior, como figura en el extracto). Los cheques emitidos antes y todavía no debitados se cargan después como movimientos «Cheque emitido antes del sistema». Se puede corregir mientras la cuenta no tenga conciliaciones."
      textoConfirmar="Guardar"
      variante={cuenta.libro_abierto ? "secundario" : "principal"}
    >
      <Campo
        id={`lb-fecha-${k}`}
        nombre="fecha_inicio"
        etiqueta="Fecha desde la que se lleva el libro"
        fecha={{ inicial: cuenta.fecha_inicio ?? `${hoy.slice(0, 7)}-01`, max: hoy }}
        className={`${CLASE_CAMPO} max-w-56`}
      />
      <Importe
        id={`lb-saldo-${k}`}
        nombre="saldo_inicial"
        etiqueta="Saldo según el banco"
        ayuda="Si la cuenta está en descubierto, con signo menos (por ejemplo, -1.500,00)."
        defaultValue={cuenta.saldo_inicial ? aTexto(cuenta.saldo_inicial) : ""}
      />
    </Accion>
  );
}

export function ImportarLibro({ cuenta }: { cuenta: string }) {
  return (
    <Accion
      accion={importarLibro}
      ocultos={{ cuenta }}
      texto="Importar libro banco"
      titulo="Importar el libro banco del sistema anterior"
      descripcion="El Excel (.xlsx o .xls) que exporta el sistema que se usa hoy (columnas Fecha Pago, Tipo, Comprob., Proveedor, Exped, Debe y Haber). Debe entra como ingreso y Haber como egreso. Se puede subir de nuevo: lo que ya estaba no se repite. Si una fila está mal, se avisa cuál y no se carga nada."
      textoConfirmar="Importar"
      ancho="40rem"
    >
      <label htmlFor="il-archivo" className={ETIQUETA}>
        Libro banco (Excel)
      </label>
      <CampoArchivo
        id="il-archivo"
        name="archivo"
        required
        accept=".xlsx,.xls,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
      />
      <p className={AYUDA}>
        Los movimientos tienen que ser desde la fecha en que se abrió el libro
        de esta cuenta y posteriores a la última conciliación cerrada.
      </p>
    </Accion>
  );
}

export function NuevoMovimiento({
  cuenta,
  tipos,
  hoy,
}: {
  cuenta: string;
  tipos: OpcionTipoApi[];
  hoy: string;
}) {
  return (
    <Accion
      accion={registrarMovimiento}
      ocultos={{ cuenta }}
      texto="Registrar movimiento"
      titulo="Nuevo movimiento del libro"
      descripcion="Los pagos a proveedores y los depósitos de la caja entran solos. Acá se cargan las transferencias recibidas (por ejemplo, el cobro de una tasa), los créditos y débitos del banco y los cheques emitidos antes del sistema."
      textoConfirmar="Registrar"
      variante="principal"
      ancho="40rem"
    >
      <label htmlFor="mv-tipo" className={ETIQUETA}>
        Tipo
      </label>
      <select
        id="mv-tipo"
        name="tipo"
        required
        defaultValue=""
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí
        </option>
        {tipos.map((t) => (
          <option key={t.valor} value={t.valor}>
            {t.etiqueta} ({t.sentido === "ingreso" ? "entra" : "sale"})
          </option>
        ))}
      </select>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Campo
            id="mv-fecha"
            nombre="fecha"
            etiqueta="Fecha"
            fecha={{ inicial: hoy, max: hoy }}
          />
        </div>
        <div>
          <Importe id="mv-importe" />
        </div>
      </div>
      <Campo
        id="mv-concepto"
        nombre="concepto"
        etiqueta="Concepto"
        maxLength={200}
        placeholder="Tasa de comercio de Ficticio SRL"
      />
      <Campo
        id="mv-comp"
        nombre="comprobante"
        etiqueta="Comprobante"
        opcional
        maxLength={40}
        placeholder="N.º de transferencia, boleta o cheque"
        ayuda="Con el mismo número que trae el extracto, la conciliación lo encuentra sola."
      />
    </Accion>
  );
}

function SelectorCuenta({
  id,
  nombre,
  etiqueta,
  abiertas,
}: {
  id: string;
  nombre: string;
  etiqueta: string;
  abiertas: CuentaBancoApi[];
}) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        {etiqueta}
      </label>
      <select
        id={id}
        name={nombre}
        required
        defaultValue=""
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí la cuenta
        </option>
        {abiertas.map((c) => (
          <option key={c.id} value={c.id}>
            {nombreCuenta(c)}
            {c.denominacion ? ` (${c.denominacion})` : ""}
          </option>
        ))}
      </select>
    </>
  );
}

export function Transferencia({
  cuentas,
  hoy,
}: {
  cuentas: CuentaBancoApi[];
  hoy: string;
}) {
  const abiertas = cuentas.filter((c) => c.activa && c.libro_abierto);
  if (abiertas.length < 2) return null;
  return (
    <Accion
      accion={transferir}
      ocultos={{}}
      texto="Transferir entre cuentas"
      titulo="Transferencia entre cuentas del municipio"
      descripcion="Se registra la salida en una cuenta y la entrada en la otra, juntas."
      textoConfirmar="Registrar"
      ancho="40rem"
    >
      <SelectorCuenta
        id="tr-origen"
        nombre="origen"
        etiqueta="Sale de"
        abiertas={abiertas}
      />
      <SelectorCuenta
        id="tr-destino"
        nombre="destino"
        etiqueta="Entra en"
        abiertas={abiertas}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Campo
            id="tr-fecha"
            nombre="fecha"
            etiqueta="Fecha"
            fecha={{ inicial: hoy, max: hoy }}
          />
        </div>
        <div>
          <Importe id="tr-importe" />
        </div>
      </div>
      <Campo
        id="tr-concepto"
        nombre="concepto"
        etiqueta="Concepto"
        opcional
        maxLength={200}
      />
      <Campo
        id="tr-comp"
        nombre="comprobante"
        etiqueta="Comprobante"
        opcional
        maxLength={40}
      />
    </Accion>
  );
}

export function AnularMovimiento({
  movimiento,
}: {
  movimiento: MovimientoApi;
}) {
  return (
    <Accion
      accion={anularMovimiento}
      ocultos={{ movimiento: movimiento.id }}
      texto="Anular"
      accesible={`el movimiento ${movimiento.concepto}`}
      titulo="Anular movimiento"
      descripcion={`${fechaCalendario(movimiento.fecha)} · ${movimiento.concepto} · ${pesos(movimiento.importe_con_signo)}. Queda en el libro como anulado.${movimiento.origen === "transferencia" ? " Se anula también el movimiento de la otra cuenta." : ""}`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo (10 caracteres o más)"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function Tolerancia({ dias, importe }: { dias: number; importe: string }) {
  return (
    <Accion
      accion={fijarTolerancia}
      ocultos={{}}
      texto="Cambiar"
      accesible="la tolerancia de la conciliación"
      titulo="Tolerancia de la conciliación"
      descripcion="Al conciliar, el sistema propone un movimiento del libro para un renglón del extracto si tienen el mismo importe y sus fechas no se separan más que estos días. Además propone las parejas «casi iguales»: el mismo día, con una diferencia de importe de hasta el máximo de abajo."
      textoConfirmar="Guardar"
    >
      <Campo
        id="tol-dias"
        nombre="tolerancia_dias"
        etiqueta="Días"
        type="number"
        min={0}
        max={60}
        defaultValue={String(dias)}
        className={`${CLASE_CAMPO} max-w-32`}
      />
      <Campo
        id="tol-importe"
        nombre="tolerancia_importe"
        etiqueta="Diferencia máxima de una pareja casi igual ($)"
        inputMode="decimal"
        maxLength={40}
        defaultValue={aTexto(importe)}
        className={`${CLASE_CAMPO} max-w-32`}
      />
      <p className={AYUDA}>De 0,01 a 100. Ejemplo: 1.</p>
    </Accion>
  );
}

export function VincularCuentasContables({
  vinculos,
}: {
  vinculos: VinculosApi;
}) {
  return (
    <Accion
      accion={guardarVinculos}
      ocultos={{}}
      texto="Vincular cuentas contables"
      titulo="Cuentas contables de bancos, movimientos y retenciones"
      descripcion="Elegí la cuenta de cada cuenta bancaria, la contrapartida de cada tipo de movimiento y la de cada retención: una cuenta patrimonial o una partida (los ingresos, con partidas de recursos; los gastos, con partidas de gastos). Con esto la conciliación propone los asientos. «Sin vincular» deja la fila vacía."
      textoConfirmar="Guardar"
      variante="principal"
      ancho="48rem"
    >
      {porGrupo(vinculos.filas).map(([grupo, filas]) => (
        <fieldset key={grupo} className="mt-4">
          <legend className="text-sm font-semibold">{grupo}</legend>
          {filas.map((f, i) => {
            const idCampo = `vc-${grupo.length}-${i}`;
            return (
              <div
                key={f.clave}
                className="mt-2 grid gap-1 sm:grid-cols-2 sm:items-center sm:gap-3"
              >
                <label htmlFor={idCampo} className="text-sm">
                  {f.nombre}
                </label>
                <select
                  id={idCampo}
                  name={`vinculo:${f.clave}`}
                  defaultValue={f.cuenta?.id ?? ""}
                  className={`${CLASE_CAMPO} sm:mt-0`}
                >
                  <option value="">Sin vincular</option>
                  {f.cuenta &&
                    !vinculos.cuentas.some((c) => c.id === f.cuenta?.id) && (
                      <option value={f.cuenta.id}>
                        {f.cuenta.codigo} {f.cuenta.nombre} (ya no se puede
                        elegir: está de baja o no es imputable)
                      </option>
                    )}
                  {porGrupo(vinculos.cuentas).map(([g, opciones]) => (
                    <optgroup key={g} label={g}>
                      {opciones.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.codigo} {c.nombre}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              </div>
            );
          })}
        </fieldset>
      ))}
    </Accion>
  );
}

// --- Conciliación ------------------------------------------------------------------------------

export function NuevaConciliacion({
  cuentas,
  hoy,
}: {
  cuentas: CuentaBancoApi[];
  hoy: string;
}) {
  const [cuenta, setCuenta] = useState("");
  if (!cuentas.some((c) => c.libro_abierto)) return null;
  return (
    <Accion
      accion={crearConciliacion}
      ocultos={{ banco: cuentas.find((c) => c.id === cuenta)?.banco ?? "" }}
      texto="Nueva conciliación"
      titulo="Nueva conciliación"
      descripcion="Con los datos del extracto del banco: el período y sus saldos. Los renglones se cargan después. Se pueden tener varios meses en curso de la misma cuenta."
      textoConfirmar="Crear"
      variante="principal"
      ancho="40rem"
    >
      <label htmlFor="cn-cuenta" className={ETIQUETA}>
        Cuenta
      </label>
      <select
        id="cn-cuenta"
        name="cuenta"
        required
        value={cuenta}
        onChange={(e) => setCuenta(e.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí la cuenta
        </option>
        {cuentas.map((c) => {
          const situacion = situacionConciliacion(c);
          return (
            <option key={c.id} value={c.id} disabled={!c.libro_abierto}>
              {nombreCuenta(c)}
              {situacion && ` (${situacion})`}
            </option>
          );
        })}
      </select>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Campo
            id="cn-desde"
            nombre="desde"
            etiqueta="Desde"
            fecha={{ max: hoy }}
          />
        </div>
        <div>
          <Campo
            id="cn-hasta"
            nombre="hasta"
            etiqueta="Hasta"
            fecha={{ max: hoy }}
          />
        </div>
        <div>
          <Importe
            id="cn-si"
            nombre="saldo_inicial"
            etiqueta="Saldo inicial del extracto"
            ayuda="Si ya está el mes anterior, es su saldo final."
          />
        </div>
        <div>
          <Importe
            id="cn-sf"
            nombre="saldo_final"
            etiqueta="Saldo final del extracto"
          />
        </div>
      </div>
    </Accion>
  );
}

export function EditarSaldos({
  extracto,
  inicial,
  final,
}: {
  extracto: string;
  inicial: string;
  final: string;
}) {
  return (
    <Accion
      accion={editarSaldos}
      ocultos={{ extracto }}
      texto="Corregir saldos del extracto"
      titulo="Saldos del extracto"
      textoConfirmar="Guardar"
    >
      <Importe
        id="es-si"
        nombre="saldo_inicial"
        etiqueta="Saldo inicial"
        defaultValue={aTexto(inicial)}
      />
      <Importe
        id="es-sf"
        nombre="saldo_final"
        etiqueta="Saldo final"
        defaultValue={aTexto(final)}
      />
    </Accion>
  );
}

/** Corrige el saldo del libro al final del período: se cambia el saldo inicial del libro. */
export function CorregirSaldoLibro({
  extracto,
  hasta,
  saldo,
  inicio,
  saldoInicial,
}: {
  extracto: string;
  hasta: string;
  saldo: string;
  inicio: string;
  saldoInicial: string;
}) {
  const [texto, setTexto] = useState(aTexto(saldo));
  const negativo = texto.trim().startsWith("-");
  const leido = leerCentavos(texto.trim().replace(/^-/, ""));
  const correcto =
    leido === null || texto.trim() === ""
      ? null
      : deCentavos(negativo ? -leido : leido);
  const diferencia = correcto === null ? null : sumar([correcto, negar(saldo)]);
  return (
    <Accion
      accion={corregirSaldoLibro}
      ocultos={{ extracto, saldo_visto: saldo }}
      texto="Corregir saldo del libro"
      titulo="Corregir el saldo del libro banco"
      descripcion="Es para cuando el libro arrancó con un saldo inicial equivocado. Si lo que falta es un movimiento, registralo en el libro banco: el saldo se corrige solo."
      textoConfirmar="Corregir"
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      ancho="36rem"
    >
      <p className="mt-3 text-sm">
        El libro da hoy <strong>{pesos(saldo)}</strong> al{" "}
        {fechaCalendario(hasta)}.
      </p>
      <label htmlFor="sl-correcto" className={ETIQUETA}>
        Saldo correcto del libro al {fechaCalendario(hasta)}
      </label>
      <input
        id="sl-correcto"
        name="saldo_correcto"
        required
        inputMode="decimal"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        className={`${CLASE_CAMPO} max-w-56 text-right`}
      />
      <p
        aria-live="polite"
        className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900"
      >
        {diferencia === null
          ? "Escribí el saldo como 1.234,56."
          : diferencia === "0.00"
            ? "Todavía no cambiaste el saldo."
            : `El saldo inicial del libro (${fechaCalendario(inicio)}) pasa de ${pesos(saldoInicial)} a ${pesos(sumar([saldoInicial, diferencia]))}. El libro de todos los meses de esta cuenta cambia en ${pesos(diferencia)}.`}
      </p>
    </Accion>
  );
}

export function AgregarRenglon({
  extracto,
  desde,
  hasta,
}: {
  extracto: string;
  desde: string;
  hasta: string;
}) {
  return (
    <Accion
      accion={agregarRenglon}
      ocultos={{ extracto }}
      texto="Agregar renglón"
      titulo="Renglón del extracto"
      descripcion="Copiá el renglón como figura en el extracto del banco."
      textoConfirmar="Agregar"
      ancho="40rem"
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Campo
            id="ar-fecha"
            nombre="fecha"
            etiqueta="Fecha"
            fecha={{ inicial: hasta, min: desde, max: hasta }}
          />
        </div>
        <div>
          <label htmlFor="ar-sentido" className={ETIQUETA}>
            Débito o crédito
          </label>
          <select
            id="ar-sentido"
            name="sentido"
            required
            defaultValue=""
            className={CLASE_CAMPO}
          >
            <option value="" disabled>
              Elegí
            </option>
            <option value="debito">Débito (sale plata)</option>
            <option value="credito">Crédito (entra plata)</option>
          </select>
        </div>
      </div>
      <Campo
        id="ar-concepto"
        nombre="concepto"
        etiqueta="Concepto"
        maxLength={200}
        placeholder="COMISION MANT CTA"
      />
      <Campo
        id="ar-comp"
        nombre="comprobante"
        etiqueta="Comprobante"
        opcional
        maxLength={40}
      />
      <Importe id="ar-importe" />
    </Accion>
  );
}

export function ImportarRenglones({ extracto }: { extracto: string }) {
  return (
    <Accion
      accion={importarRenglones}
      ocultos={{ extracto }}
      texto="Pegar o subir renglones"
      titulo="Cargar renglones del extracto"
      descripcion="Desde una planilla o el archivo del banco. Las columnas llevan títulos: Fecha, Concepto, Comprobante (opcional) e Importe (con signo menos para los débitos), o Débito y Crédito en columnas separadas. Si una fila está mal se avisa cuál y no se carga nada."
      textoConfirmar="Cargar"
      variante="principal"
      ancho="48rem"
    >
      <label htmlFor="im-texto" className={ETIQUETA}>
        Renglones pegados
      </label>
      <textarea
        id="im-texto"
        name="texto"
        rows={8}
        placeholder={
          "Fecha;Concepto;Comprobante;Débito;Crédito\n03/11/2026;TRANSF RECIBIDA;55;;20.000,00\n05/11/2026;COMISION MANT CTA;;1.500,00;"
        }
        className={`${CLASE_CAMPO} font-mono text-xs`}
      />
      <label htmlFor="im-archivo" className={ETIQUETA}>
        O el archivo del banco (resumen en PDF del Banco San Juan, del BBVA, del
        Santander o del Banco Nación, Excel .xlsx o .xls, CSV o texto) {OPCIONAL}
      </label>
      <CampoArchivo
        id="im-archivo"
        name="archivo"
        accept=".pdf,.xlsx,.xls,.csv,.txt,application/pdf,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
      />
      <p className={AYUDA}>
        Si elegís un archivo, se usa el archivo y no lo pegado. Puede traer
        arriba los datos del banco (titular, cuenta, período): se buscan los
        títulos de las columnas. Si trae la columna Saldo, se controla que cada
        saldo cierre con el anterior. El resumen en PDF del Banco San Juan se
        lee tal como lo baja el home banking (aunque traiga las dos quincenas):
        sus saldos tienen que coincidir con los de la conciliación; lo mismo el
        resumen en PDF del BBVA, el del Santander y el estado de cuenta o los
        «Últimos movimientos» del Banco Nación. Del Santander y del Banco
        Nación también podés subir el Excel de «Últimos movimientos» tal como lo baja el home banking; si la
        planilla dice el número de cuenta, tiene que ser el de esta cuenta. Los
        PDF de otros bancos todavía no se leen: copiá sus filas y pegalas.
      </p>
    </Accion>
  );
}

export function Automatico({
  extracto,
  dias,
}: {
  extracto: string;
  dias: number;
}) {
  return (
    <Accion
      accion={conciliarAutomatico}
      ocultos={{ extracto }}
      texto="Conciliar automáticamente"
      titulo="Conciliar automáticamente"
      descripcion={`Hace todo lo seguro de una vez: concilia cada pago anulado con su anulación (mismo importe y expediente, dentro del libro), empareja cada renglón con el movimiento del libro del mismo importe y fecha a no más de ${dias} día(s) si no hay dudas, concilia las comisiones e IVA del banco (si el libro viene del sistema anterior, sin agregarlas), concilia los cobros de las empresas que descuentan un porcentaje conocido y registra su comisión, y concilia las parejas del mismo día con unos centavos de diferencia, con un ajuste. Lo dudoso queda en las listas, con pistas. Se puede deshacer renglón por renglón.`}
      textoConfirmar="Conciliar"
      variante="exito"
    />
  );
}

export function Vincular({
  extracto,
  renglon,
}: {
  extracto: string;
  renglon: RenglonApi;
}) {
  if (renglon.candidatos.length === 0) return null;
  return (
    <Accion
      accion={vincular}
      ocultos={{ extracto, renglon: renglon.id }}
      texto="Elegir del libro"
      accesible={`para ${renglon.concepto}`}
      titulo="Conciliar con un movimiento del libro"
      descripcion={`Renglón del banco: ${fechaCalendario(renglon.fecha)} · ${renglon.concepto} · ${pesos(renglon.importe)}. Movimientos del libro con el mismo importe que todavía no están conciliados:`}
      textoConfirmar="Conciliar"
      ancho="44rem"
    >
      <fieldset className="mt-3 space-y-2">
        <legend className="sr-only">Movimiento del libro</legend>
        {renglon.candidatos.map((m, i) => (
          <label
            key={m.id}
            className="flex items-start gap-2 rounded-md border border-borde p-2 text-sm"
          >
            <input
              type="radio"
              name="movimiento"
              value={m.id}
              required
              defaultChecked={i === 0}
              className="mt-1"
            />
            <span>
              <span className="block">
                {fechaCalendario(m.fecha)} · {m.concepto}
              </span>
              <span className="block text-xs text-suave">
                {m.tipo_etiqueta}
                {m.comprobante ? ` · ${m.comprobante}` : ""} ·{" "}
                {pesos(m.importe_con_signo)}
              </span>
            </span>
          </label>
        ))}
      </fieldset>
    </Accion>
  );
}

export function ConciliarGrupo({
  extracto,
  sueltos,
  libres,
}: {
  extracto: string;
  sueltos: RenglonApi[];
  libres: MovimientoApi[];
}) {
  if (sueltos.length === 0 || libres.length === 0) return null;
  return (
    <Accion
      accion={conciliarGrupo}
      ocultos={{ extracto }}
      texto="Conciliar en grupo"
      titulo="Conciliar en grupo"
      descripcion="Para cuando no coinciden uno a uno: un renglón del banco con varios movimientos del libro (varios pagos debitados juntos) o varios renglones con un movimiento (un depósito acreditado en partes). Marcá los de cada lado: tienen que sumar lo mismo."
      textoConfirmar="Conciliar"
      ancho="56rem"
    >
      <CamposGrupo sueltos={sueltos} libres={libres} />
    </Accion>
  );
}

/** Dentro de la ventana: arranca sin nada marcado cada vez que se abre. */
function CamposGrupo({
  sueltos,
  libres,
}: {
  sueltos: RenglonApi[];
  libres: MovimientoApi[];
}) {
  const [renglones, setRenglones] = useState<string[]>([]);
  const [movimientos, setMovimientos] = useState<string[]>([]);
  const banco = sumar(
    sueltos.filter((r) => renglones.includes(r.id)).map((r) => r.importe),
  );
  const libro = sumar(
    libres
      .filter((m) => movimientos.includes(m.id))
      .map((m) => m.importe_con_signo),
  );
  const diferencia = sumar([
    banco,
    libro.startsWith("-") ? libro.slice(1) : `-${libro}`,
  ]);
  const alternar = (lista: string[], valor: string) =>
    lista.includes(valor)
      ? lista.filter((x) => x !== valor)
      : [...lista, valor];
  return (
    <>
      <div className="mt-3 grid gap-4 md:grid-cols-2">
        <fieldset>
          <legend className="text-sm font-medium">
            Renglones del banco sin conciliar
          </legend>
          <div className="mt-2 max-h-72 space-y-1 overflow-y-auto">
            {sueltos.map((r) => (
              <label
                key={r.id}
                className="flex items-start gap-2 rounded-md border border-borde p-2 text-sm"
              >
                <input
                  type="checkbox"
                  name="renglon_grupo"
                  value={r.id}
                  checked={renglones.includes(r.id)}
                  onChange={() => setRenglones((x) => alternar(x, r.id))}
                  className="mt-1"
                />
                <span>
                  <span className="block">
                    {fechaCalendario(r.fecha)} · {r.concepto}
                  </span>
                  <span className="block text-xs text-suave">
                    {pesos(r.importe)}
                  </span>
                </span>
              </label>
            ))}
          </div>
          <p className="mt-2 text-sm">
            Marcado del banco: <strong>{pesos(banco)}</strong>
          </p>
        </fieldset>
        <fieldset>
          <legend className="text-sm font-medium">
            Movimientos del libro sin conciliar
          </legend>
          <div className="mt-2 max-h-72 space-y-1 overflow-y-auto">
            {libres.map((m) => (
              <label
                key={m.id}
                className="flex items-start gap-2 rounded-md border border-borde p-2 text-sm"
              >
                <input
                  type="checkbox"
                  name="movimiento_grupo"
                  value={m.id}
                  checked={movimientos.includes(m.id)}
                  onChange={() => setMovimientos((x) => alternar(x, m.id))}
                  className="mt-1"
                />
                <span>
                  <span className="block">
                    {fechaCalendario(m.fecha)} · {m.concepto}
                  </span>
                  <span className="block text-xs text-suave">
                    {m.tipo_etiqueta}
                    {m.comprobante ? ` · ${m.comprobante}` : ""} ·{" "}
                    {pesos(m.importe_con_signo)}
                  </span>
                </span>
              </label>
            ))}
          </div>
          <p className="mt-2 text-sm">
            Marcado del libro: <strong>{pesos(libro)}</strong>
          </p>
        </fieldset>
      </div>
      {(renglones.length > 0 || movimientos.length > 0) && (
        <p
          role="status"
          className={`mt-3 text-sm ${aCentavos(diferencia) === 0n ? "text-exito" : "text-amber-900"}`}
        >
          {aCentavos(diferencia) === 0n
            ? "Suman lo mismo."
            : `Diferencia: ${pesos(diferencia)}.`}
          {renglones.length > 1 &&
            movimientos.length > 1 &&
            " No se concilian varios con varios: separalos en grupos."}
        </p>
      )}
    </>
  );
}

export function Desvincular({
  extracto,
  renglon,
}: {
  extracto: string;
  renglon: RenglonApi;
}) {
  return (
    <Accion
      accion={desvincular}
      ocultos={{ extracto, renglon: renglon.id }}
      texto="Desconciliar"
      accesible={renglon.concepto}
      titulo="Desconciliar renglón"
      descripcion={
        renglon.en_un_cobro
          ? "Se deshace el cobro entero, con todos sus depósitos, también los de otros meses."
          : "El renglón y el movimiento del libro quedan sueltos otra vez."
      }
      textoConfirmar="Desconciliar"
    />
  );
}

export function QuitarRenglon({
  extracto,
  renglon,
}: {
  extracto: string;
  renglon: RenglonApi;
}) {
  return (
    <Accion
      accion={quitarRenglon}
      ocultos={{ extracto, renglon: renglon.id }}
      texto="Quitar"
      accesible={renglon.concepto}
      titulo="Quitar renglón"
      descripcion={`${fechaCalendario(renglon.fecha)} · ${renglon.concepto} · ${pesos(renglon.importe)}. Para un renglón cargado por error.`}
      textoConfirmar="Quitar"
      variante="peligro"
    />
  );
}

export function RegistrarRenglon({
  extracto,
  renglon,
  tipos,
  canales,
  cobro,
  libroImportado,
}: {
  extracto: string;
  renglon: RenglonApi;
  tipos: OpcionTipoApi[];
  /** El cobro del libro que ya incluye este depósito, si el sistema lo pudo armar. */
  cobro?: MovimientoApi;
  libroImportado: boolean;
  /** Canales activos, para la recaudación y sus comisiones. */
  canales: CanalApi[];
}) {
  const inicial =
    tipos.length === 1
      ? (tipos[0]?.valor ?? "")
      : tipos.some((t) => t.valor === renglon.tipo_sugerido)
        ? (renglon.tipo_sugerido ?? "")
        : "";
  const [tipo, setTipo] = useState(inicial);
  const [canal, setCanal] = useState(renglon.canal_id ?? "");
  const [bruto, setBruto] = useState("");
  const conCanal = TIPOS_CON_CANAL.includes(tipo);
  const elegido = canales.find((c) => c.id === canal);
  return (
    <Accion
      accion={registrarRenglon}
      ocultos={{ extracto, renglon: renglon.id }}
      texto="Registrar en el libro"
      accesible={renglon.concepto}
      titulo="Registrar en el libro"
      descripcion={`Lo que el banco registró y el libro no (recaudación, comisiones, impuestos, intereses, transferencias recibidas). Se agrega al libro con la fecha y el importe del renglón: ${fechaCalendario(renglon.fecha)} · ${pesos(renglon.importe)}.`}
      textoConfirmar="Registrar"
      ancho="40rem"
    >
      {renglon.transferencia_propia && (
        <p
          role="alert"
          className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900"
        >
          Parece una transferencia entre cuentas del municipio. No es un ingreso
          ni un gasto: cargala con «Transferir entre cuentas» en Bancos (así
          entra en las dos cuentas) y después conciliá este renglón con «Elegir
          del libro».
        </p>
      )}
      {cobro ? (
        <div
          role="alert"
          className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900"
        >
          <p>
            Este depósito ya está dentro del cobro del{" "}
            {fechaCalendario(cobro.fecha)} por {pesos(cobro.importe)}: si lo
            registrás, queda dos veces en el libro. Concilialo desde «Cobros
            armados».
          </p>
          <label className="mt-2 flex gap-2">
            <input type="checkbox" name="ya_revisado" value="si" required />
            Ya lo revisé: no es parte de ese cobro
          </label>
        </div>
      ) : (
        libroImportado &&
        renglon.canal_id !== null &&
        Number(renglon.importe) > 0 && (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
            El libro viene del sistema anterior y suele traer los cobros de{" "}
            {renglon.canal}, a veces varios depósitos juntos. Antes de
            registrarlo, revisá que no esté dentro de otro cobro.
          </p>
        )
      )}
      <label htmlFor={`rr-tipo-${renglon.id}`} className={ETIQUETA}>
        Tipo
      </label>
      <select
        id={`rr-tipo-${renglon.id}`}
        name="tipo"
        required
        value={tipo}
        onChange={(e) => setTipo(e.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí
        </option>
        {tipos.map((t) => (
          <option key={t.valor} value={t.valor}>
            {t.etiqueta}
          </option>
        ))}
      </select>
      {conCanal && (
        <>
          <label htmlFor={`rr-canal-${renglon.id}`} className={ETIQUETA}>
            Canal de recaudación
          </label>
          <select
            id={`rr-canal-${renglon.id}`}
            name="canal"
            required
            value={canal}
            onChange={(e) => setCanal(e.target.value)}
            className={CLASE_CAMPO}
          >
            <option value="" disabled>
              Elegí
            </option>
            {canales.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nombre}
              </option>
            ))}
          </select>
          {canales.length === 0 && (
            <p className={AYUDA}>
              No hay canales activos: cargalos en Tesorería → Configuración.
            </p>
          )}
        </>
      )}
      {tipo === "recaudacion" && (
        <Campo
          id={`rr-bruto-${renglon.id}`}
          nombre="bruto"
          etiqueta="Bruto de la liquidación"
          opcional
          inputMode="decimal"
          maxLength={40}
          value={bruto}
          onChange={(e) => setBruto(e.target.value)}
          placeholder={aTexto(String(Math.abs(Number(renglon.importe))))}
          ayuda={
            elegido?.acredita === "neto"
              ? "Este canal acredita el neto: el asiento va por el bruto. Si no tenés la liquidación a mano, dejalo vacío y cargalo después."
              : "Si el banco acreditó el total cobrado, dejalo vacío."
          }
        />
      )}
      <Campo
        id={`rr-concepto-${renglon.id}`}
        nombre="concepto"
        etiqueta="Concepto"
        opcional
        maxLength={200}
        defaultValue={renglon.concepto}
      />
    </Accion>
  );
}

/** Registra de una vez todos los renglones sueltos con un canal reconocido. */
export function RegistrarRecaudacion({
  extracto,
  cantidad,
}: {
  extracto: string;
  cantidad: number;
}) {
  return (
    <Accion
      accion={registrarRecaudacion}
      ocultos={{ extracto }}
      texto={`Registrar recaudación (${cantidad})`}
      titulo="Registrar la recaudación del extracto"
      descripcion={`Agrega al libro, ya conciliados, los ${cantidad} renglón(es) sueltos en los que se reconoce un canal de recaudación: los créditos como cobros del canal y los débitos (comisión e IVA) como comisión del canal. El bruto de los canales que acreditan el neto se carga después, en cada cobro. Se puede deshacer renglón por renglón.`}
      textoConfirmar="Registrar"
      variante="exito"
    />
  );
}

/** Registra de una vez solo las comisiones (y su IVA) de los canales, sin tocar los créditos. */
/** Concilia el renglón con el movimiento de importe casi igual, con un ajuste. */
export function ConciliarConAjuste({ extracto, renglon }: { extracto: string; renglon: RenglonApi }) {
  const m = renglon.parecido;
  if (!m || renglon.diferencia_parecido === null) return null;
  return (
    <Accion
      accion={conciliarConAjuste}
      ocultos={{ extracto, renglon: renglon.id, movimiento: m.id }}
      texto="Conciliar con ajuste"
      accesible={renglon.concepto}
      titulo="Conciliar con ajuste"
      descripcion={`El banco dice ${pesos(renglon.importe)} el ${fechaCalendario(renglon.fecha)} («${renglon.concepto}») y el libro ${pesos(m.importe_con_signo)} el ${fechaCalendario(m.fecha)} («${m.concepto}»). Se concilian y la diferencia de ${pesos(renglon.diferencia_parecido)} se registra en el libro como ajuste. Si después lo deshacés, el ajuste se anula.`}
      textoConfirmar="Conciliar"
      variante="exito"
    />
  );
}

/** Concilia los cobros sueltos de un canal en un día: lotes del banco con lo del libro. */
/** Los lotes del banco que suman justo `objetivo` (en centavos), si hay una sola forma con
 * hasta 16 candidatos. */
function combinacionExacta(candidatos: RenglonApi[], objetivo: number): string[] | null {
  if (candidatos.length === 0 || candidatos.length > 16 || objetivo <= 0) return null;
  const valores = candidatos.map((r) => Number(aCentavos(r.importe)));
  let hallada: number | null = null;
  for (let mascara = 1; mascara < 1 << valores.length; mascara++) {
    let suma = 0;
    for (let i = 0; i < valores.length; i++) if (mascara & (1 << i)) suma += valores[i] ?? 0;
    if (suma === objetivo) {
      if (hallada !== null) return null; // más de una forma: que elija la persona
      hallada = mascara;
    }
  }
  if (hallada === null) return null;
  const elegida = hallada;
  return candidatos.filter((_, i) => elegida & (1 << i)).map((r) => r.id);
}

/** Lo que el navegador muestra dentro de la ventana (lo demás se baja). */
const A_LA_VISTA = new Set(["application/pdf", "image/png", "image/jpeg"]);

function corrido(iso: string, dias: number): string {
  const f = new Date(`${iso}T12:00:00Z`);
  f.setUTCDate(f.getUTCDate() + dias);
  return f.toISOString().slice(0, 10);
}

/** «Ver el día»: los lotes del banco y los cobros del libro de un canal alrededor de un día, la
 * liquidación subida y casillas para elegir qué conciliar junto. */
export function VerDia({
  extracto,
  dia,
  lotes,
  cobros,
  otros,
  canal,
  liquidaciones,
  toleranciaDias,
}: {
  extracto: string;
  dia: DiaCanalApi;
  lotes: RenglonApi[];
  cobros: MovimientoApi[];
  /** Cobros del libro que no nombran a ninguna empresa. */
  otros: MovimientoApi[];
  canal: CanalApi | undefined;
  liquidaciones: LiquidacionCanalApi[];
  toleranciaDias: number;
}) {
  return (
    <Accion
      accion={conciliarElegidos}
      ocultos={{ extracto, canal: dia.canal_id }}
      texto="Ver el día"
      accesible={`${dia.canal} del ${fechaCalendario(dia.fecha)}`}
      titulo={`${dia.canal}: ${fechaCalendario(dia.fecha)}`}
      descripcion={`Marcá los lotes del banco y los cobros del libro que van juntos. Si no suman lo mismo, la diferencia puede ser ${canal?.acredita === "neto" ? "la comisión de la empresa o " : ""}cobros de otros días. Se puede deshacer.`}
      textoConfirmar="Conciliar los marcados"
      variante="exito"
      ancho="60rem"
    >
      <CamposDia
        dia={dia}
        lotes={lotes}
        cobros={cobros}
        otros={otros}
        canal={canal}
        liquidaciones={liquidaciones}
        toleranciaDias={toleranciaDias}
      />
    </Accion>
  );
}

type VistaLiquidacion = {
  liquidacion: LiquidacionCanalApi;
  adjunto: LiquidacionCanalApi["adjuntos"][number] | null;
};

/**
 * El PDF, la imagen o el texto del correo, en una ventana propia por encima de «Ver el día». Al
 * cerrarla se vuelve a la conciliación con lo que estaba marcado.
 */
function VistaPrevia({
  vista,
  alCerrar,
}: {
  vista: VistaLiquidacion | null;
  alCerrar: () => void;
}) {
  const idTitulo = useId();
  const adjunto = vista?.adjunto ?? null;
  const enlace =
    vista && adjunto ? `/tesoreria/correo/adjunto?m=${vista.liquidacion.mensaje_id}&a=${adjunto.id}` : "";
  const seVe = adjunto !== null && A_LA_VISTA.has(adjunto.tipo);
  return (
    <Modal
      abierto={vista !== null}
      alCerrar={alCerrar}
      titulo={adjunto?.nombre ?? vista?.liquidacion.asunto ?? ""}
      idTitulo={idTitulo}
      ancho="70rem"
    >
      {/* Antes del documento: el foco arranca acá y Escape cierra (dentro del PDF no llega). */}
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        {seVe && (
          <a href={`${enlace}&ver=1`} target="_blank" rel="noopener" className={CLASE_BOTON_SECUNDARIO}>
            Abrir en otra pestaña
          </a>
        )}
        {adjunto && (
          <a href={enlace} className={CLASE_BOTON_SECUNDARIO}>
            Descargar
          </a>
        )}
        <button type="button" onClick={alCerrar} className={CLASE_BOTON_PRINCIPAL}>
          Cerrar
        </button>
      </div>
      {adjunto === null ? (
        <pre className="mt-3 max-h-[70dvh] overflow-auto rounded-md border border-borde p-3 text-xs whitespace-pre-wrap">
          {vista?.liquidacion.texto}
        </pre>
      ) : seVe ? (
        <iframe
          title={`Liquidación: ${adjunto.nombre}`}
          src={`${enlace}&ver=1`}
          className="mt-3 h-[70dvh] w-full rounded-md border border-borde"
        />
      ) : (
        <p className="mt-3 text-sm text-suave">
          Este tipo de archivo no se puede ver acá: bajalo con «Descargar».
        </p>
      )}
    </Modal>
  );
}

/** La comisión que el banco debitó aparte por un depósito, con aviso si no da el porcentaje. */
function ComisionDelLote({ comision: c }: { comision: ComisionLoteApi }) {
  const aviso = avisoComisionLote(c);
  return (
    <span className="block text-xs text-suave">
      Comisión del banco: {pesos(c.importe)}
      {c.coincide && c.tasa ? ` (${porcentajeTexto(c.tasa)} %)` : ""}, más {pesos(c.iva)} de IVA
      {c.lotes > 1 ? `, por ${c.lotes} depósitos juntos (${pesos(c.total_lotes)})` : ""}.
      {aviso && <span className="block text-amber-900">{aviso}</span>}
    </span>
  );
}

function CamposDia({
  dia,
  lotes,
  cobros: delCanal,
  otros,
  canal,
  liquidaciones,
  toleranciaDias,
}: {
  dia: DiaCanalApi;
  lotes: RenglonApi[];
  cobros: MovimientoApi[];
  otros: MovimientoApi[];
  canal: CanalApi | undefined;
  liquidaciones: LiquidacionCanalApi[];
  toleranciaDias: number;
}) {
  const [todoElMes, setTodoElMes] = useState(false);
  const descuenta = canal?.acredita === "neto";
  const porcentaje = descuenta ? (canal?.porcentaje ?? null) : null;
  const [verOtros, setVerOtros] = useState(false);
  const cobros = verOtros ? [...delCanal, ...otros] : delCanal;
  // null: lo que propone el porcentaje; si no, lo que eligió la persona.
  const [esComision, setEsComision] = useState<boolean | null>(null);
  const [viendo, setViendo] = useState<{ mensaje: string; adjunto: string | null } | null>(null);
  const vistaLiq = viendo ? liquidaciones.find((l) => l.mensaje_id === viendo.mensaje) : undefined;
  const vista = vistaLiq
    ? {
        liquidacion: vistaLiq,
        adjunto: viendo?.adjunto ? (vistaLiq.adjuntos.find((x) => x.id === viendo.adjunto) ?? null) : null,
      }
    : null;
  const desde = corrido(dia.fecha, -toleranciaDias);
  const hasta = corrido(dia.fecha, toleranciaDias);
  const enRango = (f: string) => todoElMes || (f >= desde && f <= hasta);
  const lotesVista = lotes.filter((r) => enRango(r.fecha));
  const cobrosVista = cobros.filter((m) => enRango(m.fecha));
  const propuesta = useMemo(() => {
    const visibles = (f: string) => todoElMes || (f >= desde && f <= hasta);
    return proponerCombinacion(
      lotes.filter((r) => visibles(r.fecha)),
      delCanal.filter((m) => visibles(m.fecha)),
      dia.fecha,
      descuenta,
      porcentaje,
    );
  }, [lotes, delCanal, dia.fecha, desde, hasta, todoElMes, descuenta, porcentaje]);
  // Arranca marcado solo lo que tiene fundamento; la «más cercana» puede ser casualidad.
  const inicial = propuesta && propuesta.tipo !== "cercana" ? propuesta : null;
  const [renglones, setRenglones] = useState<string[]>(inicial?.lotes ?? []);
  const [movimientos, setMovimientos] = useState<string[]>(inicial?.cobros ?? []);
  const mismos = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));
  const propuestaMarcada =
    propuesta !== null && mismos(renglones, propuesta.lotes) && mismos(movimientos, propuesta.cobros);
  const alternar = (lista: string[], valor: string) =>
    lista.includes(valor) ? lista.filter((x) => x !== valor) : [...lista, valor];
  const banco = sumar(lotes.filter((r) => renglones.includes(r.id)).map((r) => r.importe));
  const libro = sumar(cobros.filter((m) => movimientos.includes(m.id)).map((m) => m.importe));
  const diferencia = sumar([libro, banco.startsWith("-") ? banco.slice(1) : `-${banco}`]);
  const centDif = aCentavos(diferencia);
  const sugerida =
    movimientos.length > 0 && centDif !== 0n
      ? combinacionExacta(lotesVista, Number(aCentavos(libro)))
      : null;
  const centLibro = aCentavos(libro);
  const centBanco = aCentavos(banco);
  const coincide = coincideComision(centLibro, centDif, porcentaje);
  const marcaComision = esComision ?? coincide;
  const puedeComision = descuenta && centDif > 0n;
  // El cobro del libro del que sale justo lo marcado del banco, descontada la comisión.
  const delPorcentaje =
    porcentaje !== null && centBanco > 0n && !coincide
      ? cobros.filter((m) => {
          const bruto = aCentavos(m.importe);
          return coincideComision(bruto, bruto - centBanco, porcentaje);
        })
      : [];
  const unico = delPorcentaje.length === 1 ? delPorcentaje[0] : undefined;
  return (
    <>
      {liquidaciones.length > 0 ? (
        <section className="mt-3 rounded-md border border-borde p-3 text-sm">
          <h4 className="font-medium">Liquidaciones de {dia.canal} en la bandeja</h4>
          <ul className="mt-1 space-y-1">
            {liquidaciones.map((l) => (
              <li key={l.mensaje_id}>
                <span className="text-suave">
                  {l.recibido_en ? fechaCalendario(l.recibido_en.slice(0, 10)) : ""}
                </span>{" "}
                {l.asunto}
                {l.adjuntos.length === 0 && l.texto.trim() && (
                  <button
                    type="button"
                    onClick={() => setViendo({ mensaje: l.mensaje_id, adjunto: null })}
                    aria-pressed={viendo?.mensaje === l.mensaje_id && viendo.adjunto === null}
                    className="ml-2 underline"
                  >
                    Ver el correo
                  </button>
                )}
                {l.adjuntos.map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    onClick={() => setViendo({ mensaje: l.mensaje_id, adjunto: a.id })}
                    aria-pressed={viendo?.adjunto === a.id}
                    className="ml-2 underline"
                  >
                    Ver {a.nombre}
                  </button>
                ))}
              </li>
            ))}
          </ul>
          <VistaPrevia vista={vista} alCerrar={() => setViendo(null)} />
        </section>
      ) : (
        <p className="mt-3 text-sm text-suave">
          No hay liquidaciones de {dia.canal} en la bandeja. Se suben en Tesorería → Liquidaciones
          por correo → Subir liquidación.
        </p>
      )}
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={todoElMes} onChange={() => setTodoElMes((x) => !x)} />
        Ver todo el mes (si no, {toleranciaDias} día(s) antes y después)
      </label>
      {descuenta && otros.length > 0 && (
        <label className="mt-2 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={verOtros}
            onChange={() => {
              // Al ocultarlos se desmarcan: no se concilia algo que no está a la vista.
              if (verOtros) setMovimientos((x) => x.filter((i) => delCanal.some((m) => m.id === i)));
              setVerOtros((x) => !x);
            }}
          />
          Ver también los cobros del libro que no dicen de qué empresa son
        </label>
      )}
      <div className="mt-3 rounded-md border border-borde bg-fondo p-3 text-sm">
        <p>
          {propuesta === null
            ? "No encontré lotes y cobros de este día que sumen lo mismo. Marcalos a mano."
            : propuesta.tipo === "exacta"
              ? propuesta.diferencia === 0n
                ? "Encontré lotes y cobros que suman exactamente lo mismo."
                : "Encontré un cobro que, menos la comisión de la empresa, da justo lo que acreditó el banco."
              : propuesta.tipo === "centavos"
                ? `No hay una suma exacta. Este lote y este cobro son casi iguales y tienen los mismos centavos: parecen el mismo cobro, con ${pesos(formatearCentavos(propuesta.diferencia < 0n ? -propuesta.diferencia : propuesta.diferencia))} de diferencia para revisar.`
                : `No hay una suma exacta. La combinación más cercana queda a ${pesos(formatearCentavos(propuesta.diferencia < 0n ? -propuesta.diferencia : propuesta.diferencia))}, pero puede ser casualidad: revisala antes de conciliar.`}
        </p>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
          {propuesta && !propuestaMarcada && (
            <button
              type="button"
              className="underline"
              onClick={() => {
                setRenglones(propuesta.lotes);
                setMovimientos(propuesta.cobros);
                setEsComision(null);
              }}
            >
              {propuesta.tipo === "cercana" ? "Marcar la más cercana" : "Marcar la propuesta"}
            </button>
          )}
          <button
            type="button"
            className="underline"
            onClick={() => {
              setRenglones(lotes.filter((r) => r.fecha === dia.fecha).map((r) => r.id));
              setMovimientos(delCanal.filter((m) => m.fecha === dia.fecha).map((m) => m.id));
              setEsComision(null);
            }}
          >
            Marcar todo lo del día
          </button>
          {(renglones.length > 0 || movimientos.length > 0) && (
            <button
              type="button"
              className="underline"
              onClick={() => {
                setRenglones([]);
                setMovimientos([]);
                setEsComision(null);
              }}
            >
              Desmarcar todo
            </button>
          )}
        </div>
      </div>
      <div className="mt-3 grid gap-4 md:grid-cols-2">
        <fieldset>
          <legend className="text-sm font-medium">Lotes del banco ({lotesVista.length})</legend>
          <div className="mt-2 max-h-72 space-y-1 overflow-y-auto">
            {lotesVista.map((r) => (
              <label
                key={r.id}
                className="flex items-start gap-2 rounded-md border border-borde p-2 text-sm"
              >
                <input
                  type="checkbox"
                  name="renglon_dia"
                  value={r.id}
                  checked={renglones.includes(r.id)}
                  onChange={() => setRenglones((x) => alternar(x, r.id))}
                  className="mt-1"
                />
                <span>
                  <span className="block">
                    {fechaCalendario(r.fecha)} · {pesos(r.importe)}
                  </span>
                  <span className="block text-xs text-suave">
                    {r.concepto}
                    {r.comprobante ? ` · Comprobante ${r.comprobante}` : ""}
                  </span>
                  {r.comision && <ComisionDelLote comision={r.comision} />}
                </span>
              </label>
            ))}
          </div>
          <p className="mt-2 text-sm">
            Marcado del banco: <strong>{pesos(banco)}</strong>
          </p>
        </fieldset>
        <fieldset>
          <legend className="text-sm font-medium">Cobros del libro ({cobrosVista.length})</legend>
          <div className="mt-2 max-h-72 space-y-1 overflow-y-auto">
            {cobrosVista.map((m) => (
              <label
                key={m.id}
                className="flex items-start gap-2 rounded-md border border-borde p-2 text-sm"
              >
                <input
                  type="checkbox"
                  name="movimiento_dia"
                  value={m.id}
                  checked={movimientos.includes(m.id)}
                  onChange={() => setMovimientos((x) => alternar(x, m.id))}
                  className="mt-1"
                />
                <span>
                  <span className="block">
                    {fechaCalendario(m.fecha)} · {pesos(m.importe)}
                  </span>
                  <span className="block text-xs text-suave">
                    {m.concepto}
                    {m.comprobante ? ` · ${m.comprobante}` : ""}
                  </span>
                </span>
              </label>
            ))}
          </div>
          <p className="mt-2 text-sm">
            Marcado del libro: <strong>{pesos(libro)}</strong>
          </p>
        </fieldset>
      </div>
      <p
        role="status"
        hidden={renglones.length === 0 && movimientos.length === 0}
        className={`mt-3 text-sm ${centDif === 0n ? "text-exito" : "text-amber-900"}`}>
        {centDif === 0n
          ? "Lo marcado suma lo mismo en el banco y en el libro."
          : `Diferencia (libro − banco): ${pesos(diferencia)}: ${
              coincide && canal && porcentaje
                ? `es la comisión de ${canal.nombre} (${porcentajeTexto(porcentaje)} %)`
                : explicarDiferenciaCanal(diferencia, descuenta)
            }.`}
      </p>
      {centDif !== 0n && movimientos.length > 0 && renglones.length > 0 && (
        <fieldset className="mt-2 rounded-md border border-borde p-3 text-sm">
          <legend className="px-1 font-medium">¿A dónde va la diferencia de {pesos(diferencia)}?</legend>
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name="es_comision"
              value="no"
              checked={!puedeComision || !marcaComision}
              onChange={() => setEsComision(false)}
              className="mt-1"
            />
            <span>Dejarla en la lista de diferencias, para revisar después</span>
          </label>
          {puedeComision && (
            <label className="mt-2 flex items-start gap-2">
              <input
                type="radio"
                name="es_comision"
                value="si"
                checked={marcaComision}
                onChange={() => setEsComision(true)}
                className="mt-1"
              />
              <span>
                Registrar {pesos(diferencia)} como comisión de {dia.canal}
              </span>
            </label>
          )}
          {puedeComision && !coincide && (
            <p className={`mt-1 ${porcentaje ? "text-amber-900" : "text-suave"}`}>
              {porcentaje
                ? `Ojo: con el ${porcentajeTexto(porcentaje)} % la comisión sería ${pesos(formatearCentavos(comisionEsperada(centLibro, porcentaje)))}. Revisá si marcaste algún cobro de más o de menos.`
                : `${dia.canal} no tiene un porcentaje cargado: elegí comisión solo si la liquidación lo dice.`}
            </p>
          )}
          <label htmlFor="nota-diferencia" className="mt-3 block font-medium">
            Nota {OPCIONAL}
          </label>
          <input
            id="nota-diferencia"
            name="nota_diferencia"
            maxLength={200}
            className={CLASE_CAMPO}
          />
          <p className="mt-2 text-suave">
            Queda en Tesorería → Diferencias, con estos lotes y estos cobros. Desde ahí se concilia o se pasa al libro.
          </p>
        </fieldset>
      )}
      {unico && porcentaje && (
        <p className="mt-2 text-sm">
          El cobro del {fechaCalendario(unico.fecha)} por {pesos(unico.importe)}, menos el{" "}
          {porcentajeTexto(porcentaje)} %, da justo lo marcado del banco.{" "}
          <button
            type="button"
            className="underline"
            onClick={() => {
              setMovimientos([unico.id]);
              setEsComision(null);
              if (!enRango(unico.fecha)) setTodoElMes(true);
            }}
          >
            Marcar solo ese cobro
          </button>
        </p>
      )}
      {sugerida && (
        <p className="mt-2 text-sm">
          Hay {sugerida.length} lote(s) del banco que suman justo lo marcado del libro.{" "}
          <button type="button" className="underline" onClick={() => setRenglones(sugerida)}>
            Marcar esos lotes
          </button>
        </p>
      )}
    </>
  );
}

/** Carga, corrige o borra el bruto de la liquidación de un cobro por canal. */
export function CargarBruto({
  movimiento,
  canal,
}: {
  movimiento: MovimientoApi;
  canal: CanalApi | undefined;
}) {
  const [bruto, setBruto] = useState(movimiento.bruto ? aTexto(movimiento.bruto) : "");
  return (
    <Accion
      accion={fijarBruto}
      ocultos={{ movimiento: movimiento.id }}
      texto={movimiento.bruto ? "Corregir bruto" : "Cargar bruto"}
      accesible={movimiento.concepto}
      titulo="Bruto de la liquidación"
      descripcion={`${canal?.nombre ?? "Canal"} acreditó ${pesos(movimiento.importe)} el ${fechaCalendario(movimiento.fecha)}. El asiento va por el bruto: lo cobrado antes de la comisión, según la liquidación. La diferencia queda como comisión del canal.`}
      textoConfirmar="Guardar"
    >
      <Campo
        id={`br-${movimiento.id}`}
        nombre="bruto"
        etiqueta="Bruto"
        inputMode="decimal"
        maxLength={40}
        value={bruto}
        onChange={(e) => setBruto(e.target.value)}
        placeholder="550.000,00"
        ayuda="Dejalo vacío para borrarlo."
      />
    </Accion>
  );
}

export function CerrarConciliacion({ extracto }: { extracto: string }) {
  return (
    <Accion
      accion={cerrarConciliacion}
      ocultos={{ extracto }}
      texto="Cerrar conciliación"
      titulo="Cerrar conciliación"
      descripcion="Queda guardada como está y no se modifica más. Los movimientos del libro que el banco todavía no registró quedan como partidas pendientes para el período siguiente."
      textoConfirmar="Cerrar"
      variante="exito"
    />
  );
}

// --- Caja: configuración -----------------------------------------------------------------------

function Estado({
  id,
  activo,
  femenino,
}: {
  id: string;
  activo: boolean;
  femenino: boolean;
}) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        Estado
      </label>
      <select
        id={id}
        name="activa"
        defaultValue={activo ? "si" : "no"}
        className={`${CLASE_CAMPO} max-w-48`}
      >
        <option value="si">{femenino ? "Activa" : "Activo"}</option>
        <option value="no">{femenino ? "Dada de baja" : "Dado de baja"}</option>
      </select>
    </>
  );
}

export function FormularioCaja({ caja }: { caja?: ItemCajaApi }) {
  const k = caja?.id ?? "nueva";
  return (
    <Accion
      accion={guardarCaja}
      ocultos={caja ? { id: caja.id } : {}}
      texto={caja ? "Editar" : "Agregar caja"}
      accesible={caja ? `la caja ${caja.nombre}` : undefined}
      titulo={caja ? `Caja: ${caja.nombre}` : "Nueva caja"}
      descripcion="Cada puesto de cobro de Tesorería se abre y se cierra por separado."
      textoConfirmar="Guardar"
      variante={caja ? "secundario" : "principal"}
    >
      <Campo
        id={`cj-nombre-${k}`}
        nombre="nombre"
        etiqueta="Nombre"
        maxLength={120}
        defaultValue={caja?.nombre}
        placeholder="Caja 1"
      />
      {caja && <Estado id={`cj-estado-${k}`} activo={caja.activo} femenino />}
    </Accion>
  );
}

export function FormularioConcepto({
  concepto,
  rubros,
}: {
  concepto?: ItemCajaApi;
  /** Rubros de aranceles de Rentas (código → nombre); null si no se pudieron cargar. */
  rubros: Record<string, string> | null;
}) {
  const k = concepto?.id ?? "nuevo";
  return (
    <Accion
      accion={guardarConcepto}
      ocultos={concepto ? { id: concepto.id } : {}}
      texto={concepto ? "Editar" : "Agregar concepto"}
      accesible={concepto ? `el concepto ${concepto.nombre}` : undefined}
      titulo={
        concepto ? `Concepto: ${concepto.nombre}` : "Nuevo concepto de cobro"
      }
      descripcion="Lo que se cobra en la caja, por ejemplo una tasa. El recibo lo muestra con este nombre."
      textoConfirmar="Guardar"
      variante={concepto ? "secundario" : "principal"}
    >
      <Campo
        id={`co-nombre-${k}`}
        nombre="nombre"
        etiqueta="Nombre"
        maxLength={120}
        defaultValue={concepto?.nombre}
        placeholder="Tasa por inspección de comercios"
      />
      <Campo
        id={`co-codigo-${k}`}
        nombre="codigo_boleta"
        etiqueta="Código en la boleta de Rentas"
        opcional
        maxLength={2}
        inputMode="numeric"
        pattern="[0-9]{2}"
        defaultValue={concepto?.codigo_boleta ?? ""}
        placeholder="03"
        className={`${CLASE_CAMPO} max-w-24`}
        ayuda="Los dos números del código de barras que indican el tributo (en la Contribución sobre Inmuebles, 03). Al leer una boleta con ese código, se propone este concepto."
      />
      <Campo
        id={`co-importe-${k}`}
        nombre="importe_boleta"
        etiqueta="Importe fijo de la boleta"
        opcional
        maxLength={20}
        inputMode="decimal"
        defaultValue={aTexto(concepto?.importe_boleta)}
        placeholder="1300,00"
        className={`${CLASE_CAMPO} max-w-40`}
        ayuda="Para boletas de un solo vencimiento que siempre valen lo mismo, como los gastos sellados de $ 1.300. Al leer una boleta así, se propone este concepto aunque el código sea el de inmuebles. Si el valor cambia, actualizalo acá."
      />
      <label htmlFor={`co-ramo-${k}`} className={ETIQUETA}>
        Ramo {OPCIONAL}
      </label>
      <select
        id={`co-ramo-${k}`}
        name="ramo"
        defaultValue={concepto?.ramo ?? ""}
        aria-describedby={`co-ramo-${k}-ayuda`}
        className={`${CLASE_CAMPO} max-w-56`}
      >
        <option value="">Sin ramo</option>
        {RAMOS_CONCEPTO.map((r) => (
          <option key={r.valor} value={r.valor}>
            {r.etiqueta}
          </option>
        ))}
      </select>
      <p id={`co-ramo-${k}-ayuda`} className={AYUDA}>
        Hace falta para cobrar este concepto con tarjeta: el cobro pasa a la
        cuenta puente de Tarjetas con este ramo.
      </p>
      {rubros && (
        <fieldset className="mt-4">
          <legend className="text-sm font-medium">
            Aranceles de Rentas que se cobran con este concepto {OPCIONAL}
          </legend>
          <input type="hidden" name="con_rubros" value="si" />
          <div className="mt-1 grid gap-1 sm:grid-cols-2">
            {Object.entries(rubros).map(([g, nombre]) => (
              <label key={g} className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  name="rubros"
                  value={g}
                  defaultChecked={concepto?.rubros?.includes(g)}
                  className="mt-1"
                />
                {nombre}
              </label>
            ))}
          </div>
          <p className={AYUDA}>
            Al cobrar una liquidación de Rentas, el recibo usa el concepto de
            cada rubro. Cada rubro va en un solo concepto.
          </p>
        </fieldset>
      )}
      {concepto && (
        <Estado
          id={`co-estado-${k}`}
          activo={concepto.activo}
          femenino={false}
        />
      )}
    </Accion>
  );
}

export function FormularioPosnet({ posnet }: { posnet?: ItemCajaApi }) {
  const k = posnet?.id ?? "nuevo";
  return (
    <Accion
      accion={guardarPosnet}
      ocultos={posnet ? { id: posnet.id } : {}}
      texto={posnet ? "Editar" : "Agregar posnet"}
      accesible={posnet ? `el posnet ${posnet.nombre}` : undefined}
      titulo={posnet ? `Posnet: ${posnet.nombre}` : "Nuevo posnet"}
      descripcion="Cada posnet en que la caja cobra con tarjeta. Al cobrar con tarjeta se elige en cuál se pasó."
      textoConfirmar="Guardar"
      variante={posnet ? "secundario" : "principal"}
    >
      <Campo
        id={`pn-nombre-${k}`}
        nombre="nombre"
        etiqueta="Nombre"
        maxLength={120}
        defaultValue={posnet?.nombre}
        placeholder="Clover Mini · Fiserv"
      />
      {posnet && <Estado id={`pn-estado-${k}`} activo={posnet.activo} femenino={false} />}
    </Accion>
  );
}

export function FijarRecibo({
  anio,
  proximo,
}: {
  anio: number;
  proximo: number;
}) {
  return (
    <Accion
      accion={fijarRecibo}
      ocultos={{ anio: String(anio) }}
      texto="Cambiar"
      accesible="el próximo número de recibo"
      titulo={`Próximo recibo de caja ${anio}`}
      descripcion="Para seguir la numeración que usa hoy la caja. No puede ser menor o igual que uno ya usado."
      textoConfirmar="Guardar"
    >
      <Campo
        id="rc-proximo"
        nombre="proximo"
        etiqueta="Próximo número"
        type="number"
        min={1}
        defaultValue={String(proximo)}
        className={`${CLASE_CAMPO} max-w-40`}
      />
    </Accion>
  );
}

// --- Caja: operación ---------------------------------------------------------------------------

export function AbrirCaja({
  caja,
  sugerido,
}: {
  caja: { id: string; nombre: string };
  sugerido: string | null;
}) {
  return (
    <Accion
      accion={abrirCaja}
      ocultos={{ caja: caja.id }}
      texto="Abrir caja"
      accesible={caja.nombre}
      titulo={`Abrir ${caja.nombre}`}
      descripcion={
        sugerido === null
          ? "Con el efectivo con que arranca la caja hoy."
          : `Al cerrar la vez anterior quedaron ${pesos(sugerido)} en la caja. Si arranca con otro importe, escribí el motivo.`
      }
      observacion={sugerido === null ? "no" : "opcional"}
      etiquetaObservacion="Motivo, si el efectivo es otro"
      textoConfirmar="Abrir"
      variante="principal"
    >
      <Importe
        id={`ab-fondo-${caja.id}`}
        nombre="fondo_inicial"
        etiqueta="Efectivo de apertura"
        defaultValue={sugerido ? aTexto(sugerido) : "0"}
      />
    </Accion>
  );
}

interface Renglon {
  clave: number;
  concepto: string;
  importe: string;
  /** Si el renglón es una boleta de Rentas leída con el lector. */
  boleta?: BoletaLeidaApi;
}

export function Cobrar({
  dia,
  conceptos,
  posnets,
  cuentas,
}: {
  dia: string;
  conceptos: ItemCajaApi[];
  posnets: ItemCajaApi[];
  cuentas: CuentaBancoApi[];
}) {
  const activos = conceptos.filter((c) => c.activo);
  if (activos.length === 0) {
    return (
      <p className="rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
        Para cobrar, cargá los conceptos en Tesorería → Configuración.
      </p>
    );
  }
  return (
    <Accion
      accion={cobrar}
      ocultos={{ dia }}
      texto="Nuevo cobro"
      titulo="Nuevo cobro"
      descripcion="Pasá el lector por la boleta o la liquidación de aranceles, o cargá el concepto a mano. Se emite el recibo con el número que sigue."
      textoConfirmar="Cobrar"
      variante="principal"
      ancho="52rem"
    >
      <CamposCobro
        activos={activos}
        posnets={posnets.filter((p) => p.activo)}
        cuentas={cuentas.filter((c) => c.activa)}
      />
    </Accion>
  );
}

const LARGO_CODIGO_BOLETA = 50;
/** El código de barras de una liquidación de aranceles de 1908; las boletas empiezan con 6404. */
const esLiquidacion = (codigo: string) => /^1908\d{12}$/.test(codigo);

/** Dentro de la ventana: se vuelve a armar vacío cada vez que se abre. */
function CamposCobro({
  activos,
  posnets,
  cuentas,
}: {
  activos: ItemCajaApi[];
  posnets: ItemCajaApi[];
  cuentas: CuentaBancoApi[];
}) {
  const [renglones, setRenglones] = useState<Renglon[]>([
    { clave: 1, concepto: "", importe: "" },
  ]);
  const [medio, setMedio] = useState("efectivo");
  const [codigo, setCodigo] = useState("");
  const [leyendo, setLeyendo] = useState(false);
  const [aviso, setAviso] = useState<{ ok: boolean; texto: string } | null>(
    null,
  );
  const [liquidaciones, setLiquidaciones] = useState<LiquidacionLeidaApi[]>([]);
  const [numero, setNumero] = useState("");
  const [buscando, setBuscando] = useState(false);
  const [avisoLiq, setAvisoLiq] = useState<{
    ok: boolean;
    texto: string;
  } | null>(null);
  const deLiquidaciones = liquidaciones.reduce(
    (acc, l) => acc + Math.round(Number(l.importe) * 100),
    0,
  );
  const total = renglones.reduce<number | null>((acc, r) => {
    if (acc === null) return null;
    if (!r.importe.trim()) return acc;
    const c = centavos(r.importe);
    return c === null ? null : acc + c;
  }, deLiquidaciones);
  const conBoleta =
    liquidaciones.length > 0 || renglones.some((r) => r.boleta);
  const siguiente = (todos: Renglon[]) =>
    Math.max(0, ...todos.map((x) => x.clave)) + 1;

  async function leer(valor: string) {
    const limpio = valor.replace(/\s/g, "");
    if (!limpio || leyendo) return;
    if (esLiquidacion(limpio)) {
      setCodigo("");
      setAviso(null);
      await buscar(limpio);
      return;
    }
    setLeyendo(true);
    setAviso(null);
    const r = await leerBoleta(limpio);
    setLeyendo(false);
    setCodigo("");
    if (!r.ok) {
      setAviso({ ok: false, texto: r.mensaje });
      return;
    }
    const b = r.boleta;
    if (b.recibo_anterior) {
      setAviso({
        ok: false,
        texto: `La boleta n.º ${b.numero} ya se cobró en la caja (recibo n.º ${b.recibo_anterior}).`,
      });
      return;
    }
    if (renglones.some((x) => x.boleta?.numero === b.numero)) {
      setAviso({
        ok: false,
        texto: `La boleta n.º ${b.numero} ya está en este cobro.`,
      });
      return;
    }
    setRenglones((todos) => {
      // El renglón vacío del principio se reemplaza por la boleta.
      const quedan = todos.filter(
        (x) => x.boleta || x.concepto || x.importe.trim(),
      );
      return [
        ...quedan,
        {
          clave: siguiente(todos),
          concepto: b.concepto_id ?? "",
          importe: aTexto(b.importe),
          boleta: b,
        },
      ];
    });
    setAviso({
      ok: true,
      texto: `Boleta n.º ${b.numero}: ${pesos(b.importe)} (vto. ${fechaCalendario(b.vencimiento)}).${
        b.concepto_id
          ? ` Concepto propuesto: ${b.concepto}; si es otro, cambialo.`
          : ` Elegí el concepto: ningún concepto tiene el código ${b.tributo} en Configuración.`
      }`,
    });
  }

  async function buscar(texto: string) {
    if (!texto.trim() || buscando) return;
    setBuscando(true);
    setAvisoLiq(null);
    const r = await leerLiquidacion(texto);
    setBuscando(false);
    if (!r.ok) {
      setAvisoLiq({ ok: false, texto: r.mensaje });
      return;
    }
    const l = r.liquidacion;
    if (liquidaciones.some((x) => x.id === l.id)) {
      setAvisoLiq({
        ok: false,
        texto: `La liquidación ${l.numero} ya está en este cobro.`,
      });
      return;
    }
    setNumero("");
    setLiquidaciones((todas) => [...todas, l]);
    // El renglón vacío del principio ya no hace falta.
    setRenglones((todos) =>
      todos.filter((x) => x.boleta || x.concepto || x.importe.trim()),
    );
    // Quién paga viene en la liquidación; lo que ya se escribió no se pisa.
    for (const [campo, valor] of [
      ["cb-contrib", l.contribuyente],
      ["cb-doc", l.documento],
    ] as const) {
      const el = document.getElementById(campo) as HTMLInputElement | null;
      if (el && !el.value.trim()) el.value = valor;
    }
    setAvisoLiq({
      ok: true,
      texto: `Liquidación ${l.numero} de ${l.contribuyente}: ${pesos(l.importe)}.`,
    });
  }

  return (
    <>
      <div className="rounded-md border border-marca-200 bg-marca-50 p-3">
        <label htmlFor="cb-codigo" className="block text-sm font-medium">
          Código de barras: boleta de Rentas o liquidación de aranceles
        </label>
        <input
          id="cb-codigo"
          // Sin name: no viaja con el formulario; cada boleta leída va en su renglón.
          value={codigo}
          autoFocus
          inputMode="numeric"
          autoComplete="off"
          maxLength={80}
          disabled={leyendo}
          placeholder="Pasá el lector por el código de barras"
          aria-describedby="cb-codigo-ayuda cb-codigo-aviso"
          onChange={(e) => {
            const v = e.target.value;
            setCodigo(v);
            const limpio = v.replace(/\s/g, "");
            if (limpio.length === LARGO_CODIGO_BOLETA || esLiquidacion(limpio))
              void leer(v);
          }}
          onKeyDown={(e) => {
            // El lector termina con Enter: no tiene que mandar el formulario.
            if (e.key === "Enter") {
              e.preventDefault();
              void leer(codigo);
            }
          }}
          className={`${CLASE_CAMPO} font-mono`}
        />
        <p id="cb-codigo-ayuda" className={AYUDA}>
          El lector escribe los números solo. Sin lector, escribilos (son{" "}
          {LARGO_CODIGO_BOLETA} en la boleta) y apretá Enter. El importe sale de la boleta según el
          vencimiento del día.
        </p>
        <p
          id="cb-codigo-aviso"
          role="status"
          aria-live="polite"
          className={`mt-1 text-sm ${aviso ? (aviso.ok ? "text-green-800" : "text-error") : "sr-only"}`}
        >
          {leyendo ? "Leyendo la boleta…" : (aviso?.texto ?? "")}
        </p>
      </div>
      <div className="mt-3 rounded-md border border-borde p-3">
        <label htmlFor="cb-liq" className="block text-sm font-medium">
          Liquidación de aranceles sin lector: número
        </label>
        <div className="flex items-start gap-2">
          <input
            id="cb-liq"
            // Sin name: cada liquidación encontrada viaja aparte.
            value={numero}
            autoComplete="off"
            maxLength={40}
            placeholder="A-000012/2027"
            aria-describedby="cb-liq-aviso"
            onChange={(e) => setNumero(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void buscar(numero);
              }
            }}
            className={`${CLASE_CAMPO} max-w-56`}
          />
          <button
            type="button"
            disabled={buscando}
            onClick={() => void buscar(numero)}
            className="mt-1 rounded-md border border-borde bg-white px-3 py-2 text-sm"
          >
            {buscando ? "Buscando…" : "Agregar liquidación"}
          </button>
        </div>
        <p
          id="cb-liq-aviso"
          role="status"
          aria-live="polite"
          className={`mt-1 text-sm ${avisoLiq ? (avisoLiq.ok ? "text-green-800" : "text-error") : "sr-only"}`}
        >
          {avisoLiq?.texto ?? ""}
        </p>
      </div>
      <div className="mt-4 grid gap-3 sm:grid-cols-[1fr_14rem]">
        <div>
          <Campo
            id="cb-contrib"
            nombre="contribuyente"
            etiqueta="Quién paga"
            maxLength={200}
            placeholder="Nombre y apellido o razón social"
          />
        </div>
        <div>
          <Campo
            id="cb-doc"
            nombre="documento"
            etiqueta="DNI o CUIT"
            opcional={!conBoleta}
            ayuda={conBoleta ? "Con boletas o liquidaciones de Rentas va siempre." : undefined}
            maxLength={13}
            inputMode="numeric"
          />
        </div>
      </div>
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Conceptos</legend>
        <div className="mt-2 space-y-2">
          {liquidaciones.map((l) => (
            <div
              key={l.id}
              className="flex items-start justify-between gap-3 rounded-md border border-borde bg-gray-50 p-2 text-sm"
            >
              <input type="hidden" name="liquidacion" value={l.id} />
              <div>
                <p className="font-medium">
                  Liquidación {l.numero} · {l.contribuyente}
                </p>
                {l.objeto && <p className="text-suave">{l.objeto}</p>}
                <ul>
                  {l.renglones.map((x) => (
                    <li key={x.detalle}>
                      {x.concepto}: {pesos(x.importe)}
                    </li>
                  ))}
                </ul>
              </div>
              <button
                type="button"
                onClick={() => {
                  setLiquidaciones((todas) =>
                    todas.filter((x) => x.id !== l.id),
                  );
                  setAvisoLiq(null);
                  if (liquidaciones.length === 1 && renglones.length === 0)
                    setRenglones([{ clave: 1, concepto: "", importe: "" }]);
                }}
                className="rounded-md border border-borde bg-white px-2 py-2"
              >
                Quitar<span className="sr-only"> liquidación {l.numero}</span>
              </button>
            </div>
          ))}
          {renglones.map((r, i) => (
            <div
              key={r.clave}
              className="grid gap-2 rounded-md border border-borde p-2 sm:grid-cols-[1fr_1fr_9rem_auto] sm:items-end"
            >
              <input
                type="hidden"
                name="codigo_barras"
                value={r.boleta?.codigo ?? ""}
              />
              <div>
                <label
                  htmlFor={`cb-con-${r.clave}`}
                  className="block text-xs text-suave"
                >
                  Concepto {i + 1}
                </label>
                <select
                  id={`cb-con-${r.clave}`}
                  name="concepto"
                  required
                  value={r.concepto}
                  onChange={(e) =>
                    setRenglones((todos) =>
                      todos.map((x) =>
                        x.clave === r.clave
                          ? { ...x, concepto: e.target.value }
                          : x,
                      ),
                    )
                  }
                  className={CLASE_CAMPO}
                >
                  <option value="" disabled>
                    Elegí
                  </option>
                  {activos.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.nombre}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label
                  htmlFor={`cb-det-${r.clave}`}
                  className="block text-xs text-suave"
                >
                  {r.boleta ? r.boleta.detalle : "Detalle (opcional)"}
                </label>
                <input
                  id={`cb-det-${r.clave}`}
                  name="detalle"
                  maxLength={r.boleta ? 120 : 200}
                  placeholder={
                    r.boleta ? "Agregar un detalle (opcional)" : "Período, padrón, dominio…"
                  }
                  className={CLASE_CAMPO}
                />
              </div>
              <div>
                <label
                  htmlFor={`cb-imp-${r.clave}`}
                  className="block text-xs text-suave"
                >
                  Importe
                </label>
                <input
                  id={`cb-imp-${r.clave}`}
                  name="importe"
                  required
                  inputMode="decimal"
                  value={r.importe}
                  readOnly={Boolean(r.boleta)}
                  title={r.boleta ? "Sale de la boleta" : undefined}
                  onChange={(e) =>
                    setRenglones((todos) =>
                      todos.map((x) =>
                        x.clave === r.clave
                          ? { ...x, importe: e.target.value }
                          : x,
                      ),
                    )
                  }
                  className={`${CLASE_CAMPO} text-right ${r.boleta ? "bg-gray-100" : ""}`}
                />
              </div>
              {renglones.length > 1 || liquidaciones.length > 0 ? (
                <button
                  type="button"
                  onClick={() =>
                    setRenglones((todos) =>
                      todos.filter((x) => x.clave !== r.clave),
                    )
                  }
                  className="rounded-md border border-borde px-2 py-2 text-sm"
                >
                  Quitar<span className="sr-only"> concepto {i + 1}</span>
                </button>
              ) : (
                <span />
              )}
            </div>
          ))}
        </div>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() =>
              setRenglones((todos) => [
                ...todos,
                { clave: siguiente(todos), concepto: "", importe: "" },
              ])
            }
            className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm"
          >
            Agregar otro concepto
          </button>
          <p className="text-sm">
            Total:{" "}
            <strong>
              {total === null
                ? "revisá los importes"
                : pesos((total / 100).toFixed(2))}
            </strong>
          </p>
        </div>
      </fieldset>
      <label htmlFor="cb-medio" className={ETIQUETA}>
        Medio de pago
      </label>
      <select
        id="cb-medio"
        name="medio"
        value={medio}
        onChange={(e) => setMedio(e.target.value)}
        className={`${CLASE_CAMPO} max-w-56`}
      >
        <option value="efectivo">Efectivo</option>
        <option value="tarjeta">Tarjeta</option>
        <option value="transferencia">Transferencia</option>
        <option value="cheque">Cheque</option>
      </select>
      {medio === "tarjeta" &&
        (posnets.length === 0 ? (
          <p className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
            Para cobrar con tarjeta, cargá los posnet en Tesorería →
            Configuración → Caja.
          </p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="cb-posnet" className={ETIQUETA}>
                Posnet
              </label>
              <select
                id="cb-posnet"
                name="posnet"
                required
                defaultValue={posnets.length === 1 ? (posnets[0]?.id ?? "") : ""}
                className={CLASE_CAMPO}
              >
                <option value="" disabled>
                  Elegí
                </option>
                {posnets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.nombre}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="cb-clase" className={ETIQUETA}>
                Tarjeta de
              </label>
              <select
                id="cb-clase"
                name="tarjeta_clase"
                required
                defaultValue=""
                className={CLASE_CAMPO}
              >
                <option value="" disabled>
                  Elegí
                </option>
                <option value="debito">Débito</option>
                <option value="credito">Crédito</option>
              </select>
            </div>
            <div>
              <Campo
                id="cb-marca"
                nombre="tarjeta_marca"
                etiqueta="Tarjeta"
                maxLength={40}
                placeholder="Visa, Mastercard…"
              />
            </div>
            <div>
              <Campo
                id="cb-cupon"
                nombre="tarjeta_cupon"
                etiqueta="N.º de cupón del ticket"
                opcional
                maxLength={30}
              />
            </div>
            <p className={`${AYUDA} sm:col-span-2`}>
              Pasá la tarjeta en el posnet por el total y cobrá cuando salga
              aprobada. Por ahora el posnet no está conectado al sistema: el
              importe se escribe en el posnet.
            </p>
          </div>
        ))}
      {medio === "transferencia" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="cb-cuenta" className={ETIQUETA}>
              Cuenta del municipio que recibió
            </label>
            <select
              id="cb-cuenta"
              name="transferencia_cuenta"
              required
              defaultValue={cuentas.length === 1 ? (cuentas[0]?.id ?? "") : ""}
              className={CLASE_CAMPO}
            >
              <option value="" disabled>
                Elegí
              </option>
              {cuentas.map((c) => (
                <option key={c.id} value={c.id}>
                  {nombreCuenta(c)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <Campo
              id="cb-ref"
              nombre="transferencia_referencia"
              etiqueta="N.º de operación"
              opcional
              maxLength={40}
            />
          </div>
          <p className={`${AYUDA} sm:col-span-2`}>
            No entra solo al libro banco: se confirma con el crédito del
            extracto en la conciliación.
          </p>
        </div>
      )}
      {medio === "cheque" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <Campo
              id="cb-chb"
              nombre="cheque_banco"
              etiqueta="Banco del cheque"
              maxLength={80}
            />
          </div>
          <div>
            <Campo
              id="cb-chn"
              nombre="cheque_numero"
              etiqueta="Número del cheque"
              maxLength={30}
            />
          </div>
        </div>
      )}
    </>
  );
}

export function AnularCobro({
  dia,
  recibo,
  id,
}: {
  dia: string;
  recibo: string;
  id: string;
}) {
  return (
    <Accion
      accion={anularCobro}
      ocultos={{ dia, cobro: id }}
      texto="Anular"
      accesible={`el recibo ${recibo}`}
      titulo={`Anular recibo n.º ${recibo}`}
      descripcion="El recibo queda en la lista como anulado y no suma en la caja."
      observacion="obligatoria"
      etiquetaObservacion="Motivo (10 caracteres o más)"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function Depositar({
  jornada,
  cuentas,
}: {
  jornada: JornadaApi;
  cuentas: CuentaBancoApi[];
}) {
  const abiertas = cuentas.filter((c) => c.activa && c.libro_abierto);
  if (abiertas.length === 0) {
    return (
      <p className="text-sm text-suave">
        Para depositar, primero abrí el libro de la cuenta en Tesorería →
        Bancos.
      </p>
    );
  }
  return (
    <Accion
      accion={depositar}
      ocultos={{ dia: jornada.id }}
      texto="Depositar en el banco"
      titulo="Depósito en una cuenta del municipio"
      descripcion={`Hay ${pesos(jornada.arqueo.esperado)} en efectivo en la caja. El depósito entra solo al libro banco de la cuenta.`}
      textoConfirmar="Registrar depósito"
      ancho="44rem"
    >
      <label htmlFor="dp-cuenta" className={ETIQUETA}>
        Cuenta
      </label>
      <select
        id="dp-cuenta"
        name="cuenta"
        required
        defaultValue=""
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí la cuenta
        </option>
        {abiertas.map((c) => (
          <option key={c.id} value={c.id}>
            {nombreCuenta(c)}
            {c.denominacion ? ` (${c.denominacion})` : ""}
          </option>
        ))}
      </select>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Campo
            id="dp-boleta"
            nombre="comprobante"
            etiqueta="N.º de boleta de depósito"
            maxLength={40}
          />
        </div>
        <div>
          <Importe
            id="dp-efectivo"
            nombre="efectivo"
            etiqueta="Efectivo a depositar"
            defaultValue={aTexto(jornada.arqueo.esperado)}
          />
        </div>
      </div>
      {jornada.cartera.length > 0 && (
        <fieldset className="mt-4">
          <legend className="text-sm font-medium">Cheques en la caja</legend>
          <div className="mt-2 space-y-1">
            {jornada.cartera.map((ch) => (
              <label
                key={ch.cobro_id}
                className="flex items-center gap-2 text-sm"
              >
                <input
                  type="checkbox"
                  name="cheque"
                  value={ch.cobro_id}
                  defaultChecked
                />
                {ch.banco} n.º {ch.numero} · {pesos(ch.importe)}{" "}
                <span className="text-suave">
                  (recibo {ch.recibo} del {fechaCalendario(ch.fecha)})
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
    </Accion>
  );
}

export function AnularDeposito({
  dia,
  id,
  texto,
}: {
  dia: string;
  id: string;
  texto: string;
}) {
  return (
    <Accion
      accion={anularDeposito}
      ocultos={{ dia, deposito: id }}
      texto="Anular"
      accesible={`el depósito ${texto}`}
      titulo="Anular depósito"
      descripcion={`${texto}. Se anula también en el libro banco y los cheques vuelven a la caja.`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo (10 caracteres o más)"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function CerrarCaja({ jornada }: { jornada: JornadaApi }) {
  return (
    <Accion
      accion={cerrarCaja}
      ocultos={{ dia: jornada.id }}
      texto="Cerrar caja"
      titulo={`Cerrar ${jornada.caja}`}
      descripcion={`Contá el efectivo. Según el sistema tiene que haber ${pesos(jornada.arqueo.esperado)} (apertura ${pesos(jornada.arqueo.fondo_inicial)} + cobros en efectivo ${pesos(jornada.arqueo.cobrado_efectivo)} − depositado ${pesos(jornada.arqueo.depositado_efectivo)}). Después del cierre la caja de hoy no se modifica.`}
      textoConfirmar="Cerrar"
      variante="exito"
    >
      <CamposCierre esperado={jornada.arqueo.esperado} />
    </Accion>
  );
}

/** Dentro de la ventana: arranca con lo esperado de ese momento cada vez que se abre. */
function CamposCierre({ esperado }: { esperado: string }) {
  const [contado, setContado] = useState(aTexto(esperado));
  const c = centavos(contado);
  const diferencia = c === null ? null : BigInt(c) - aCentavos(esperado);
  const hayDiferencia = diferencia !== null && diferencia !== 0n;
  return (
    <>
      <label htmlFor="cc-contado" className={ETIQUETA}>
        Efectivo contado
      </label>
      <input
        id="cc-contado"
        name="efectivo_contado"
        required
        inputMode="decimal"
        value={contado}
        onChange={(e) => setContado(e.target.value)}
        className={`${CLASE_CAMPO} max-w-56 text-right`}
      />
      {hayDiferencia && (
        <>
          <p role="status" className="mt-2 text-sm text-amber-900">
            {diferencia > 0n ? "Sobran" : "Faltan"}{" "}
            {pesos(
              (
                Number(diferencia < 0n ? -diferencia : diferencia) / 100
              ).toFixed(2),
            )}
            .
          </p>
          <label htmlFor="cc-motivo" className={ETIQUETA}>
            Motivo de la diferencia
          </label>
          <textarea
            id="cc-motivo"
            name="observacion"
            required
            minLength={3}
            maxLength={1000}
            rows={3}
            className={CLASE_CAMPO}
          />
        </>
      )}
    </>
  );
}

export function FormularioCanal({
  canal,
  acredita,
}: {
  canal?: CanalApi;
  acredita: { valor: string; etiqueta: string }[];
}) {
  const k = canal?.id ?? "nuevo";
  const [nombre, setNombre] = useState(canal?.nombre ?? "");
  const [credito, setCredito] = useState(canal?.frases_credito ?? "");
  const [comision, setComision] = useState(canal?.frases_comision ?? "");
  const [libro, setLibro] = useState(canal?.frases_libro ?? "");
  const [modo, setModo] = useState<string>(canal?.acredita ?? "");
  const [tasas, setTasas] = useState(canal?.tasas_comision ?? "");
  const [porcentaje, setPorcentaje] = useState(
    canal?.porcentaje ? porcentajeTexto(canal.porcentaje) : "",
  );
  return (
    <Accion
      accion={guardarCanal}
      ocultos={canal ? { id: canal.id } : {}}
      texto={canal ? "Editar" : "Agregar canal"}
      accesible={canal ? `el canal ${canal.nombre}` : undefined}
      titulo={canal ? `Canal: ${canal.nombre}` : "Nuevo canal de recaudación"}
      descripcion="Por dónde entran los cobros (botón de pago, Red Link, Pago Fácil, tarjetas…) y cómo los escribe el banco en el extracto, para reconocerlos solos al conciliar."
      textoConfirmar="Guardar"
      variante={canal ? "secundario" : "principal"}
      ancho="40rem"
    >
      <Campo
        id={`cn-nombre-${k}`}
        nombre="nombre"
        etiqueta="Nombre"
        maxLength={80}
        value={nombre}
        onChange={(e) => setNombre(e.target.value)}
        placeholder="Plus Pago"
      />
      <label htmlFor={`cn-credito-${k}`} className={ETIQUETA}>
        Cómo figura el cobro en el extracto
      </label>
      <textarea
        id={`cn-credito-${k}`}
        name="frases_credito"
        rows={2}
        maxLength={500}
        value={credito}
        onChange={(e) => setCredito(e.target.value)}
        placeholder="CR BOTON PAGO"
        className={CLASE_CAMPO}
        aria-describedby={`cn-credito-ayuda-${k}`}
      />
      <p id={`cn-credito-ayuda-${k}`} className={AYUDA}>
        Una o varias frases, separadas por punto y coma, tal como las escribe el
        banco. No importan mayúsculas ni tildes. Ejemplo: «CR POR DEBIN; CR TRANS
        INM HOME BANKING».
      </p>
      <label htmlFor={`cn-comision-${k}`} className={ETIQUETA}>
        Cómo figura la comisión {OPCIONAL}
      </label>
      <textarea
        id={`cn-comision-${k}`}
        name="frases_comision"
        rows={2}
        maxLength={500}
        value={comision}
        onChange={(e) => setComision(e.target.value)}
        placeholder="COMICION BOTON DE PAGO"
        className={CLASE_CAMPO}
        aria-describedby={`cn-comision-ayuda-${k}`}
      />
      <p id={`cn-comision-ayuda-${k}`} className={AYUDA}>
        Solo si el banco debita la comisión en un renglón aparte. El «I.V.A.» que
        viene justo después se toma como parte de la comisión.
      </p>
      <label htmlFor={`cn-libro-${k}`} className={ETIQUETA}>
        Cómo figura el cobro en el libro banco {OPCIONAL}
      </label>
      <textarea
        id={`cn-libro-${k}`}
        name="frases_libro"
        rows={2}
        maxLength={500}
        value={libro}
        onChange={(e) => setLibro(e.target.value)}
        placeholder="PLUS PAGO; PLUS PAGOS"
        className={CLASE_CAMPO}
        aria-describedby={`cn-libro-ayuda-${k}`}
      />
      <p id={`cn-libro-ayuda-${k}`} className={AYUDA}>
        Para conciliar el canal por el total del mes cuando el libro carga lo
        cobrado cada día y el banco acredita por lote. Ejemplo: «RECAUD.RED
        LINK».
      </p>
      <label htmlFor={`cn-acredita-${k}`} className={ETIQUETA}>
        Qué acredita el banco
      </label>
      <select
        id={`cn-acredita-${k}`}
        name="acredita"
        required
        value={modo}
        onChange={(e) => setModo(e.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí
        </option>
        {acredita.map((a) => (
          <option key={a.valor} value={a.valor}>
            {a.etiqueta}
          </option>
        ))}
      </select>
      <p className={AYUDA}>
        Si acredita el neto, el bruto se carga en cada cobro desde la
        liquidación: el asiento siempre va por el bruto.
      </p>
      {modo === "neto" && (
        <>
          <label htmlFor={`cn-porcentaje-${k}`} className={ETIQUETA}>
            Porcentaje que descuenta, con IVA {OPCIONAL}
          </label>
          <input
            id={`cn-porcentaje-${k}`}
            name="porcentaje"
            inputMode="decimal"
            maxLength={8}
            value={porcentaje}
            onChange={(e) => setPorcentaje(e.target.value)}
            placeholder="4,84"
            className={`${CLASE_CAMPO} max-w-40 text-right`}
            aria-describedby={`cn-porcentaje-ayuda-${k}`}
          />
          <p id={`cn-porcentaje-ayuda-${k}`} className={AYUDA}>
            Con el porcentaje, la conciliación reconoce sola la comisión y avisa
            si no coincide. Si varía o no lo sabés, dejalo vacío: la comisión se
            registra a mano.
          </p>
        </>
      )}
      {modo === "bruto" && (
        <>
          <label htmlFor={`cn-tasas-${k}`} className={ETIQUETA}>
            Porcentajes de la comisión que debita aparte, sin IVA {OPCIONAL}
          </label>
          <input
            id={`cn-tasas-${k}`}
            name="tasas_comision"
            maxLength={60}
            value={tasas}
            onChange={(e) => setTasas(e.target.value)}
            placeholder="1,15; 2,15"
            className={`${CLASE_CAMPO} max-w-60`}
            aria-describedby={`cn-tasas-ayuda-${k}`}
          />
          <p id={`cn-tasas-ayuda-${k}`} className={AYUDA}>
            Uno o varios, separados por punto y coma. Sirven para mostrar cada comisión junto a su
            depósito y avisar cuando no da. Vacío: no se controla.
          </p>
        </>
      )}
      {canal && <Estado id={`cn-estado-${k}`} activo={canal.activo} femenino={false} />}
    </Accion>
  );
}
