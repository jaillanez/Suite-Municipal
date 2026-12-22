"use client";

import { useState } from "react";

import { CampoFecha } from "@/components/CampoFecha";
import { CLASE_CAMPO } from "@/components/Modal";
import {
  type AcreditableApi,
  type LiquidacionTarjetaApi,
  type OpcionTarjetaApi,
  aCentavos,
  deCentavos,
  leerCentavos,
} from "@/lib/bancos";
import { fechaCalendario } from "@/lib/fechas";
import { pesos } from "@/lib/presupuesto";

import { Accion } from "../presupuesto/Accion";
import {
  anularCobroTarjeta,
  anularLiquidacion,
  registrarCobroTarjeta,
  registrarLiquidacion,
  vincularLiquidacion,
} from "./acciones-fondos";

const ETIQUETA = "mt-4 block text-sm font-medium";
const AYUDA = "mt-1 text-xs text-suave";
const OPCIONAL = <span className="font-normal text-suave">(opcional)</span>;

/** Campo controlado: React no lo vacía si el servidor rechaza el formulario. */
export function Texto({
  id,
  nombre,
  etiqueta,
  valor,
  cambiar,
  ayuda,
  opcional = false,
  importe = false,
  ...resto
}: {
  id: string;
  nombre: string;
  etiqueta: string;
  valor: string;
  cambiar: (v: string) => void;
  ayuda?: string;
  opcional?: boolean;
  importe?: boolean;
} & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) {
  return (
    <div>
      <label htmlFor={id} className={ETIQUETA}>
        {etiqueta} {opcional && OPCIONAL}
      </label>
      <input
        id={id}
        name={nombre}
        required={!opcional}
        value={valor}
        onChange={(e) => cambiar(e.target.value)}
        aria-describedby={ayuda ? `${id}-ayuda` : undefined}
        className={importe ? `${CLASE_CAMPO} text-right` : CLASE_CAMPO}
        {...(importe ? { inputMode: "decimal" as const, placeholder: "1.234,56", maxLength: 40 } : {})}
        {...resto}
      />
      {ayuda && (
        <p id={`${id}-ayuda`} className={AYUDA}>
          {ayuda}
        </p>
      )}
    </div>
  );
}

/** Fecha controlada, con el mismo aspecto que `Texto`. */
export function Fecha({
  id,
  nombre,
  etiqueta,
  valor,
  cambiar,
  ayuda,
  max,
}: {
  id: string;
  nombre: string;
  etiqueta: string;
  valor: string;
  cambiar: (v: string) => void;
  ayuda?: string;
  max?: string;
}) {
  return (
    <div>
      <label htmlFor={id} className={ETIQUETA}>
        {etiqueta}
      </label>
      <CampoFecha
        id={id}
        name={nombre}
        required
        max={max}
        value={valor}
        alCambiar={cambiar}
        aria-describedby={ayuda ? `${id}-ayuda` : undefined}
        className={CLASE_CAMPO}
      />
      {ayuda && (
        <p id={`${id}-ayuda`} className={AYUDA}>
          {ayuda}
        </p>
      )}
    </div>
  );
}

export function Opciones({
  id,
  nombre,
  etiqueta,
  opciones,
  valor,
  cambiar,
}: {
  id: string;
  nombre: string;
  etiqueta: string;
  opciones: OpcionTarjetaApi[];
  valor: string;
  cambiar: (v: string) => void;
}) {
  return (
    <div>
      <label htmlFor={id} className={ETIQUETA}>
        {etiqueta}
      </label>
      <select id={id} name={nombre} required value={valor} onChange={(e) => cambiar(e.target.value)} className={CLASE_CAMPO}>
        <option value="">Elegí…</option>
        {opciones.map((o) => (
          <option key={o.valor} value={o.valor}>
            {o.etiqueta}
          </option>
        ))}
      </select>
    </div>
  );
}

/** Lo cobrado con tarjeta en el día, como figura en el parte de Tesorería. */
export function CargarCobro({
  hoy,
  clases,
  ramos,
}: {
  hoy: string;
  clases: OpcionTarjetaApi[];
  ramos: OpcionTarjetaApi[];
}) {
  const [fecha, setFecha] = useState(hoy);
  const [clase, setClase] = useState("");
  const [ramo, setRamo] = useState("");
  const [tarjeta, setTarjeta] = useState("");
  const [importe, setImporte] = useState("");
  const [detalle, setDetalle] = useState("");
  return (
    <Accion
      accion={registrarCobroTarjeta}
      ocultos={{}}
      texto="Cargar cobro del día"
      titulo="Cobro con tarjeta del día"
      descripcion="Lo cobrado con tarjeta en la ventanilla, por tarjeta y ramo, como figura en el parte de Tesorería (por ejemplo, «TARJ.CTO VS»: crédito, Visa). El asiento va contra la cuenta puente de la tarjeta hasta que la procesadora lo acredite."
      textoConfirmar="Cargar"
      variante="principal"
    >
      <div className="grid gap-x-4 sm:grid-cols-2">
        <Fecha id="ct-fecha" nombre="fecha" etiqueta="Fecha del cobro" max={hoy} valor={fecha} cambiar={setFecha} />
        <Texto
          id="ct-tarjeta"
          nombre="tarjeta"
          etiqueta="Tarjeta"
          maxLength={40}
          placeholder="Visa"
          valor={tarjeta}
          cambiar={setTarjeta}
          ayuda="Como figura en la liquidación: Visa, Mastercard…"
        />
        <Opciones id="ct-clase" nombre="clase" etiqueta="Crédito o débito" opciones={clases} valor={clase} cambiar={setClase} />
        <Opciones id="ct-ramo" nombre="ramo" etiqueta="Ramo" opciones={ramos} valor={ramo} cambiar={setRamo} />
        <Texto id="ct-importe" nombre="importe" etiqueta="Importe cobrado" importe valor={importe} cambiar={setImporte} />
        <Texto
          id="ct-detalle"
          nombre="detalle"
          etiqueta="Detalle"
          opcional
          maxLength={200}
          valor={detalle}
          cambiar={setDetalle}
          ayuda="Por ejemplo, el renglón del parte."
        />
      </div>
    </Accion>
  );
}

/** Una liquidación de la procesadora (Fiserv), con el control de que cierre. */
export function CargarLiquidacion({
  hoy,
  clases,
  cuentas,
}: {
  hoy: string;
  clases: OpcionTarjetaApi[];
  cuentas: { id: string; nombre: string }[];
}) {
  const [numero, setNumero] = useState("");
  const [tarjeta, setTarjeta] = useState("");
  const [clase, setClase] = useState("");
  const [operacion, setOperacion] = useState("");
  const [pago, setPago] = useState(hoy);
  const [cuenta, setCuenta] = useState(cuentas.length === 1 ? (cuentas[0]?.id ?? "") : "");
  const [bruto, setBruto] = useState("");
  const [arancel, setArancel] = useState("");
  const [iva, setIva] = useState("");
  const [otros, setOtros] = useState("");
  const [neto, setNeto] = useState("");
  const partes = [bruto, arancel, iva, otros].map(leerCentavos);
  const calculado =
    bruto.trim() && partes.every((p) => p !== null)
      ? (partes[0] as bigint) - (partes[1] as bigint) - (partes[2] as bigint) - (partes[3] as bigint)
      : null;
  const declarado = neto.trim() ? leerCentavos(neto) : null;
  return (
    <Accion
      accion={registrarLiquidacion}
      ocultos={{}}
      texto="Cargar liquidación"
      titulo="Liquidación de la procesadora"
      descripcion="Copiá los datos de la liquidación de Fiserv: el número, la fecha de las operaciones (de presentación) y la de pago, y los importes. Bruto menos arancel, IVA y otros descuentos tiene que dar el neto que acredita el banco."
      textoConfirmar="Cargar"
      variante="principal"
      ancho="44rem"
    >
      <div className="grid gap-x-4 sm:grid-cols-3">
        <Texto id="lq-numero" nombre="numero" etiqueta="N.º de liquidación" maxLength={30} valor={numero} cambiar={setNumero} />
        <Texto id="lq-tarjeta" nombre="tarjeta" etiqueta="Tarjeta" maxLength={40} placeholder="Visa" valor={tarjeta} cambiar={setTarjeta} />
        <Opciones id="lq-clase" nombre="clase" etiqueta="Crédito o débito" opciones={clases} valor={clase} cambiar={setClase} />
        <Fecha
          id="lq-operacion"
          nombre="fecha_operacion"
          etiqueta="Fecha de operación"
          max={hoy}
          valor={operacion}
          cambiar={setOperacion}
          ayuda="La de los cupones (presentación)."
        />
        <Fecha id="lq-pago" nombre="fecha_pago" etiqueta="Fecha de pago" valor={pago} cambiar={setPago} />
        <div>
          <label htmlFor="lq-cuenta" className={ETIQUETA}>
            Cuenta donde acredita
          </label>
          <select id="lq-cuenta" name="cuenta" required value={cuenta} onChange={(e) => setCuenta(e.target.value)} className={CLASE_CAMPO}>
            <option value="">Elegí…</option>
            {cuentas.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nombre}
              </option>
            ))}
          </select>
        </div>
        <Texto id="lq-bruto" nombre="bruto" etiqueta="Bruto" importe valor={bruto} cambiar={setBruto} />
        <Texto id="lq-arancel" nombre="arancel" etiqueta="Arancel" importe opcional valor={arancel} cambiar={setArancel} />
        <Texto id="lq-iva" nombre="iva" etiqueta="IVA" importe opcional valor={iva} cambiar={setIva} />
        <Texto
          id="lq-otros"
          nombre="otros"
          etiqueta="Otros descuentos"
          importe
          opcional
          valor={otros}
          cambiar={setOtros}
          ayuda="Descuento financiero, retenciones."
        />
        <Texto id="lq-neto" nombre="neto" etiqueta="Neto" importe valor={neto} cambiar={setNeto} />
      </div>
      {calculado !== null && (
        <p
          role="status"
          className={`mt-3 text-sm ${declarado !== null && declarado !== calculado ? "text-error" : "text-suave"}`}
        >
          Bruto menos descuentos: {pesos(deCentavos(calculado))}
          {declarado !== null && declarado !== calculado && " · no coincide con el neto"}
        </p>
      )}
    </Accion>
  );
}

/** Vincula una liquidación con la acreditación del libro banco (o la desvincula). */
export function VincularLiquidacion({
  liquidacion,
  acreditables,
}: {
  liquidacion: LiquidacionTarjetaApi;
  acreditables: AcreditableApi[];
}) {
  const posibles = acreditables.filter(
    (a) => a.cuenta_id === liquidacion.cuenta_id && a.fecha >= liquidacion.fecha_operacion,
  );
  const [elegida, setElegida] = useState("");
  const quien = `la liquidación n.º ${liquidacion.numero}`;
  if (liquidacion.acreditacion_id) {
    return (
      <Accion
        accion={vincularLiquidacion}
        ocultos={{ liquidacion: liquidacion.id, movimiento: "" }}
        texto="Desvincular"
        accesible={quien}
        titulo={`Desvincular ${quien}`}
        descripcion="La liquidación vuelve a quedar sin acreditación y el asiento de esa acreditación deja de contarla."
        textoConfirmar="Desvincular"
      />
    );
  }
  return (
    <Accion
      accion={vincularLiquidacion}
      ocultos={{ liquidacion: liquidacion.id }}
      texto="Vincular acreditación"
      accesible={quien}
      titulo={`Acreditación de ${quien}`}
      descripcion={`Elegí el crédito del libro banco en el que la procesadora acreditó este neto (${pesos(liquidacion.neto)}). Varias liquidaciones pueden ir a la misma acreditación: cuando sus netos suman lo acreditado, el asiento queda completo. Salen las recaudaciones por canal de ${liquidacion.banco} desde el ${fechaCalendario(liquidacion.fecha_operacion)}.`}
      textoConfirmar="Vincular"
      ancho="44rem"
      soloAviso={posibles.length === 0}
    >
      {posibles.length === 0 ? (
        <p className="mt-3 text-sm text-suave">
          No hay acreditaciones para elegir. Registrá primero el crédito del extracto como recaudación por canal, en la
          conciliación de la cuenta.
        </p>
      ) : (
        <>
          <label htmlFor={`vl-${liquidacion.id}`} className={ETIQUETA}>
            Acreditación
          </label>
          <select
            id={`vl-${liquidacion.id}`}
            name="movimiento"
            required
            value={elegida}
            onChange={(e) => setElegida(e.target.value)}
            className={CLASE_CAMPO}
          >
            <option value="">Elegí…</option>
            {posibles.map((a) => {
              const falta = deCentavos(aCentavos(a.importe) - aCentavos(a.vinculado));
              return (
                <option key={a.id} value={a.id}>
                  {a.descripcion}
                  {a.vinculado !== "0.00" ? ` (falta vincular ${pesos(falta)})` : ""}
                </option>
              );
            })}
          </select>
        </>
      )}
    </Accion>
  );
}

export function AnularCobroTarjeta({ id, descripcion }: { id: string; descripcion: string }) {
  return (
    <Accion
      accion={anularCobroTarjeta}
      ocultos={{ cobro: id }}
      texto="Anular"
      accesible={descripcion}
      titulo="Anular cobro con tarjeta"
      descripcion={`${descripcion}. Queda en la lista como anulado y no suma en la cuenta puente.`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo (10 caracteres o más)"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function AnularLiquidacion({ liquidacion }: { liquidacion: LiquidacionTarjetaApi }) {
  return (
    <Accion
      accion={anularLiquidacion}
      ocultos={{ liquidacion: liquidacion.id }}
      texto="Anular"
      accesible={`la liquidación n.º ${liquidacion.numero}`}
      titulo={`Anular liquidación n.º ${liquidacion.numero}`}
      descripcion="Queda en la lista como anulada y no cuenta en la cuenta puente. Se puede volver a cargar con el mismo número."
      observacion="obligatoria"
      etiquetaObservacion="Motivo (10 caracteres o más)"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}
