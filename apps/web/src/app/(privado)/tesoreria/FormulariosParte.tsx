"use client";

import { useState } from "react";

import { CLASE_CAMPO } from "@/components/Modal";
import {
  type CreditoParteApi,
  type OpcionTarjetaApi,
  type ParteApi,
  aCentavos,
  deCentavos,
  leerCentavos,
} from "@/lib/bancos";
import { fechaCalendario } from "@/lib/fechas";
import { pesos } from "@/lib/presupuesto";

import { Accion } from "../presupuesto/Accion";
import { Opciones, Texto } from "./FormulariosTarjetas";
import { anularParte, confirmarParte, guardarParte } from "./acciones-fondos";

const ETIQUETA = "mt-4 block text-sm font-medium";

function importeDe(parte: ParteApi | undefined, ramo: string): string {
  const r = parte?.ramos.find((x) => x.ramo === ramo);
  return r ? r.importe.replace(".", ",") : "";
}

/** Carga (o corrige) el parte de un día: transferencias o QR de una cuenta, por ramo. */
export function CargarParte({
  hoy,
  cuentas,
  medios,
  parte,
}: {
  hoy: string;
  cuentas: { id: string; nombre: string }[];
  medios: OpcionTarjetaApi[];
  parte?: ParteApi;
}) {
  const [fecha, setFecha] = useState(parte?.fecha ?? hoy);
  const [medio, setMedio] = useState(parte?.medio ?? "");
  const [cuenta, setCuenta] = useState(parte?.cuenta_id ?? (cuentas.length === 1 ? (cuentas[0]?.id ?? "") : ""));
  const [inmuebles, setInmuebles] = useState(importeDe(parte, "inmuebles"));
  const [comercio, setComercio] = useState(importeDe(parte, "comercio"));
  const [varios, setVarios] = useState(importeDe(parte, "varios"));
  const [detalle, setDetalle] = useState(parte?.detalle ?? "");
  const partes = [inmuebles, comercio, varios].map((x) => (x.trim() ? leerCentavos(x) : 0n));
  const suma = partes.every((p) => p !== null) ? partes.reduce((a, b) => (a as bigint) + (b as bigint), 0n) : null;
  const sufijo = parte?.id ?? "nuevo";
  const quien = parte ? `el parte de ${parte.medio_etiqueta.toLowerCase()} del ${fechaCalendario(parte.fecha)}` : undefined;
  return (
    <Accion
      accion={guardarParte}
      ocultos={{ id: parte?.id ?? "" }}
      texto={parte ? "Corregir" : "Cargar parte del día"}
      accesible={quien}
      titulo={parte ? `Corregir ${quien}` : "Parte del día: transferencias o QR"}
      descripcion="Copiá del parte de Tesorería lo cobrado por transferencia (o por QR) de cada ramo, por ejemplo «TRANSFERENCIA INMUEBLE». El asiento va por estos importes; los créditos del banco se confirman después."
      textoConfirmar="Guardar"
      variante={parte ? undefined : "principal"}
      ancho="40rem"
    >
      {!parte && (
        <div className="grid gap-x-4 sm:grid-cols-2">
          <Texto id="pa-fecha" nombre="fecha" etiqueta="Fecha del parte" type="date" max={hoy} valor={fecha} cambiar={setFecha} />
          <Opciones id="pa-medio" nombre="medio" etiqueta="Medio" opciones={medios} valor={medio} cambiar={setMedio} />
          <div className="sm:col-span-2">
            <label htmlFor="pa-cuenta" className={ETIQUETA}>
              Cuenta donde entran
            </label>
            <select id="pa-cuenta" name="cuenta" required value={cuenta} onChange={(e) => setCuenta(e.target.value)} className={CLASE_CAMPO}>
              <option value="">Elegí…</option>
              {cuentas.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.nombre}
                </option>
              ))}
            </select>
            <p className="mt-1 text-xs text-suave">Por lo general: transferencias en el San Juan 640, QR en el Santander.</p>
          </div>
        </div>
      )}
      <div className="grid gap-x-4 sm:grid-cols-3">
        <Texto id={`pa-inm-${sufijo}`} nombre="inmuebles" etiqueta="Inmuebles" importe opcional valor={inmuebles} cambiar={setInmuebles} />
        <Texto id={`pa-com-${sufijo}`} nombre="comercio" etiqueta="Comercio" importe opcional valor={comercio} cambiar={setComercio} />
        <Texto id={`pa-var-${sufijo}`} nombre="varios" etiqueta="Varios" importe opcional valor={varios} cambiar={setVarios} />
      </div>
      <Texto
        id={`pa-det-${sufijo}`}
        nombre="detalle"
        etiqueta="Detalle"
        opcional
        maxLength={200}
        valor={detalle}
        cambiar={setDetalle}
      />
      {suma !== null && suma > 0n && (
        <p role="status" className="mt-3 text-sm text-suave">
          Total del parte: {pesos(deCentavos(suma))}
        </p>
      )}
    </Accion>
  );
}

/** Tilda, uno por uno, los créditos del libro banco que corresponden al parte. */
export function ConfirmarCreditos({ parte, candidatos }: { parte: ParteApi; candidatos: CreditoParteApi[] }) {
  const opciones = [...parte.creditos, ...candidatos.filter((c) => c.cuenta_id === parte.cuenta_id)];
  const [tildados, setTildados] = useState<Set<string>>(new Set(parte.creditos.map((c) => c.id)));
  const suma = opciones.filter((c) => tildados.has(c.id)).reduce((a, c) => a + aCentavos(c.cobrado), 0n);
  const falta = aCentavos(parte.total) - suma;
  const quien = `el parte de ${parte.medio_etiqueta.toLowerCase()} del ${fechaCalendario(parte.fecha)}`;
  const alternar = (id: string) =>
    setTildados((t) => {
      const n = new Set(t);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  return (
    <Accion
      accion={confirmarParte}
      ocultos={{ parte: parte.id }}
      texto="Confirmar créditos"
      accesible={quien}
      titulo={`Créditos del parte de ${parte.medio_etiqueta.toLowerCase()} del ${fechaCalendario(parte.fecha)}`}
      descripcion={`Tildá los créditos de ${parte.cuenta} que corresponden a este parte (${pesos(parte.total)}). Pueden ser de otro día: una transferencia que llegó después se confirma en el parte al que pertenece. Si el banco acreditó el neto (QR), cuenta el bruto cargado en la conciliación.`}
      textoConfirmar="Guardar"
      ancho="44rem"
      soloAviso={opciones.length === 0}
    >
      {opciones.length === 0 ? (
        <p className="mt-3 text-sm text-suave">
          No hay créditos para elegir. Registrá primero los créditos del extracto en la conciliación de la cuenta
          (como transferencia recibida o recaudación por canal).
        </p>
      ) : (
        <fieldset className="mt-3">
          <legend className="sr-only">Créditos del libro banco</legend>
          <ul className="max-h-80 divide-y divide-borde overflow-y-auto rounded-md border border-borde">
            {opciones.map((c) => (
              <li key={c.id} className="flex items-start gap-2 px-2 py-1.5 text-sm">
                <input
                  type="checkbox"
                  id={`cc-${parte.id}-${c.id}`}
                  name="movimiento"
                  value={c.id}
                  checked={tildados.has(c.id)}
                  onChange={() => alternar(c.id)}
                  className="mt-0.5 size-4"
                />
                <label htmlFor={`cc-${parte.id}-${c.id}`} className="flex-1">
                  {fechaCalendario(c.fecha)} · {c.concepto} · {pesos(c.importe)}
                  {c.cobrado !== c.importe && <span className="text-suave"> (bruto {pesos(c.cobrado)})</span>}
                  <span className="block text-xs text-suave">{c.tipo_etiqueta}</span>
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
      <p role="status" className={`mt-3 text-sm ${falta === 0n ? "text-exito" : "text-suave"}`}>
        Tildado: {pesos(deCentavos(suma))} ·{" "}
        {falta === 0n
          ? "coincide con el parte"
          : falta > 0n
            ? `falta ${pesos(deCentavos(falta))}`
            : `sobra ${pesos(deCentavos(-falta))}`}
      </p>
    </Accion>
  );
}

export function AnularParte({ parte }: { parte: ParteApi }) {
  const quien = `el parte de ${parte.medio_etiqueta.toLowerCase()} del ${fechaCalendario(parte.fecha)}`;
  return (
    <Accion
      accion={anularParte}
      ocultos={{ parte: parte.id }}
      texto="Anular"
      accesible={quien}
      titulo={`Anular ${quien}`}
      descripcion="Queda en la lista como anulado y sus créditos confirmados quedan libres para otro parte."
      observacion="obligatoria"
      etiquetaObservacion="Motivo (10 caracteres o más)"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}
