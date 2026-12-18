"use client";

import { useState } from "react";

import { CLASE_CAMPO } from "@/components/Modal";
import { type ColectorApi, type OpcionTarjetaApi, leerCentavos, porcentaje } from "@/lib/bancos";
import { pesos } from "@/lib/presupuesto";

import { Accion } from "../presupuesto/Accion";
import { Opciones, Texto } from "./FormulariosTarjetas";
import { anularRendicion, guardarColector, registrarRendicion } from "./acciones-fondos";

const ETIQUETA = "mt-4 block text-sm font-medium";

/** Alta o cambio de un colector: número, nombre y porcentaje que cobra. */
export function EditarColector({ colector }: { colector?: ColectorApi }) {
  const [numero, setNumero] = useState(colector ? String(colector.numero) : "");
  const [nombre, setNombre] = useState(colector?.nombre ?? "");
  const [pct, setPct] = useState(colector ? String(Number(colector.porcentaje)).replace(".", ",") : "");
  const [activo, setActivo] = useState(colector?.activo === false ? "no" : "si");
  const quien = colector ? `el colector n.º ${colector.numero} ${colector.nombre}` : undefined;
  return (
    <Accion
      accion={guardarColector}
      ocultos={{ id: colector?.id ?? "" }}
      texto={colector ? "Editar" : "Agregar colector"}
      accesible={quien}
      titulo={colector ? `Editar ${quien}` : "Nuevo colector"}
      descripcion="El porcentaje es lo que le corresponde al colector sobre lo que cobra, como figura en su informe («porcentaje para el colector»). Si lo cambiás, vale para las rendiciones que se carguen después."
      textoConfirmar="Guardar"
      variante={colector ? undefined : "principal"}
    >
      <div className="grid gap-x-4 sm:grid-cols-3">
        <Texto
          id={`co-numero-${colector?.id ?? "nuevo"}`}
          nombre="numero"
          etiqueta="N.º de colector"
          inputMode="numeric"
          maxLength={5}
          placeholder="56"
          valor={numero}
          cambiar={setNumero}
        />
        <div className="sm:col-span-2">
          <Texto
            id={`co-nombre-${colector?.id ?? "nuevo"}`}
            nombre="nombre"
            etiqueta="Nombre y apellido"
            maxLength={120}
            valor={nombre}
            cambiar={setNombre}
          />
        </div>
        <Texto
          id={`co-pct-${colector?.id ?? "nuevo"}`}
          nombre="porcentaje"
          etiqueta="Porcentaje"
          inputMode="decimal"
          maxLength={6}
          placeholder="10"
          valor={pct}
          cambiar={setPct}
          ayuda="De 0 a 100."
        />
        {colector && (
          <div>
            <label htmlFor={`co-activo-${colector.id}`} className={ETIQUETA}>
              Estado
            </label>
            <select
              id={`co-activo-${colector.id}`}
              name="activo"
              value={activo}
              onChange={(e) => setActivo(e.target.value)}
              className={CLASE_CAMPO}
            >
              <option value="si">Activo</option>
              <option value="no">Dado de baja</option>
            </select>
          </div>
        )}
      </div>
    </Accion>
  );
}

/** Lo que entregó un colector: cuánto cobró, de qué ramo y dónde quedó la plata. */
export function CargarRendicion({
  hoy,
  colectores,
  ramos,
  destinos,
  cuentas,
}: {
  hoy: string;
  colectores: ColectorApi[];
  ramos: OpcionTarjetaApi[];
  destinos: OpcionTarjetaApi[];
  cuentas: { id: string; nombre: string }[];
}) {
  const activos = colectores.filter((c) => c.activo);
  const [colector, setColector] = useState(activos.length === 1 ? (activos[0]?.id ?? "") : "");
  const [fecha, setFecha] = useState(hoy);
  const [ramo, setRamo] = useState("");
  const [destino, setDestino] = useState("");
  const [cuenta, setCuenta] = useState(cuentas.length === 1 ? (cuentas[0]?.id ?? "") : "");
  const [importe, setImporte] = useState("");
  const [detalle, setDetalle] = useState("");
  const elegido = activos.find((c) => c.id === colector);
  const centavos = importe.trim() ? leerCentavos(importe) : null;
  const comision =
    elegido && centavos !== null && centavos > 0n ? (Number(centavos) * Number(elegido.porcentaje)) / 10000 : null;
  return (
    <Accion
      accion={registrarRendicion}
      ocultos={{}}
      texto="Cargar rendición"
      titulo="Rendición de colector"
      descripcion="Lo que cobró el colector, como figura en su informe. El asiento va por todo lo cobrado (Debe donde quedó la plata, Haber el recurso del ramo); su porcentaje no se descuenta acá: se lista aparte para el expediente de pago."
      textoConfirmar="Cargar"
      variante="principal"
      ancho="40rem"
      soloAviso={activos.length === 0}
    >
      {activos.length === 0 ? (
        <p className="mt-3 text-sm text-suave">
          Todavía no hay colectores activos. Agregalo primero con «Agregar colector», en la sección «Colectores» de esta
          página.
        </p>
      ) : (
        <div className="grid gap-x-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label htmlFor="re-colector" className={ETIQUETA}>
              Colector
            </label>
            <select
              id="re-colector"
              name="colector"
              required
              value={colector}
              onChange={(e) => setColector(e.target.value)}
              className={CLASE_CAMPO}
            >
              <option value="">Elegí…</option>
              {activos.map((c) => (
                <option key={c.id} value={c.id}>
                  n.º {c.numero} {c.nombre} ({porcentaje(c.porcentaje)})
                </option>
              ))}
            </select>
          </div>
          <Texto id="re-fecha" nombre="fecha" etiqueta="Fecha" type="date" max={hoy} valor={fecha} cambiar={setFecha} />
          <Opciones id="re-ramo" nombre="ramo" etiqueta="Ramo" opciones={ramos} valor={ramo} cambiar={setRamo} />
          <div className="sm:col-span-2">
            <Opciones
              id="re-destino"
              nombre="destino"
              etiqueta="Cómo entregó lo cobrado"
              opciones={destinos}
              valor={destino}
              cambiar={setDestino}
            />
          </div>
          {destino === "banco" && (
            <div className="sm:col-span-2">
              <label htmlFor="re-cuenta" className={ETIQUETA}>
                Cuenta donde depositó o transfirió
              </label>
              <select
                id="re-cuenta"
                name="cuenta"
                required
                value={cuenta}
                onChange={(e) => setCuenta(e.target.value)}
                className={CLASE_CAMPO}
              >
                <option value="">Elegí…</option>
                {cuentas.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.nombre}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-xs text-suave">
                Se carga el ingreso en el libro banco de esa cuenta, para conciliarlo con el extracto.
              </p>
            </div>
          )}
          <Texto id="re-importe" nombre="importe" etiqueta="Importe cobrado" importe valor={importe} cambiar={setImporte} />
          <Texto
            id="re-detalle"
            nombre="detalle"
            etiqueta="Detalle"
            opcional
            maxLength={300}
            valor={detalle}
            cambiar={setDetalle}
            ayuda="Por ejemplo, el n.º del informe."
          />
        </div>
      )}
      {elegido && comision !== null && (
        <p role="status" className="mt-3 text-sm text-suave">
          Le corresponden al colector {pesos(comision.toFixed(2))} ({porcentaje(elegido.porcentaje)}). El sistema lo
          calcula al guardar, redondeado al centavo.
        </p>
      )}
    </Accion>
  );
}

export function AnularRendicion({ id, descripcion }: { id: string; descripcion: string }) {
  return (
    <Accion
      accion={anularRendicion}
      ocultos={{ rendicion: id }}
      texto="Anular"
      accesible={descripcion}
      titulo="Anular rendición de colector"
      descripcion={`${descripcion}. Queda en la lista como anulada y no suma en la comisión. Si fue al banco, también se anula su ingreso del libro banco (si no está conciliado).`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo (10 caracteres o más)"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}
