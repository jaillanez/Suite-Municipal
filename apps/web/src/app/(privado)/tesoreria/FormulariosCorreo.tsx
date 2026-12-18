"use client";

import { useState } from "react";

import { CLASE_CAMPO } from "@/components/Modal";
import type { CorreoConfigApi, MensajeCorreoApi } from "@/lib/bancos";

import { Accion } from "../presupuesto/Accion";
import { Texto } from "./FormulariosTarjetas";
import { guardarCorreo, leerCorreo, probarCorreo, revisarCorreo } from "./acciones-fondos";

const ETIQUETA = "mt-4 block text-sm font-medium";

/** Buzón donde llegan las liquidaciones. La contraseña se escribe, pero nunca se muestra la guardada. */
export function ConfigurarCorreo({ config }: { config: CorreoConfigApi }) {
  const [servidor, setServidor] = useState(config.servidor);
  const [puerto, setPuerto] = useState(String(config.puerto || 993));
  const [usuario, setUsuario] = useState(config.usuario);
  const [clave, setClave] = useState("");
  const [ver, setVer] = useState(false);
  const [carpetas, setCarpetas] = useState(config.carpetas.join("\n") || "INBOX");
  const [frases, setFrases] = useState(config.frases.join("\n"));
  const [hora, setHora] = useState(config.hora || "07:00");
  const [activo, setActivo] = useState(config.activo);
  return (
    <Accion
      accion={guardarCorreo}
      ocultos={{}}
      texto={config.servidor ? "Cambiar" : "Configurar el correo"}
      accesible="el correo de liquidaciones"
      titulo="Correo de liquidaciones"
      descripcion="1908 entra a este correo todos los días, trae los correos de liquidaciones y los deja en la bandeja para revisar. Solo lee: no borra ni marca nada."
      textoConfirmar="Guardar"
      variante={config.servidor ? undefined : "principal"}
      ancho="40rem"
    >
      <div className="grid gap-x-4 sm:grid-cols-3">
        <div className="sm:col-span-2">
          <Texto
            id="co-servidor"
            nombre="servidor"
            etiqueta="Servidor de correo (IMAP)"
            ayuda="Por ejemplo «mail.rivadavia.gob.ar». Lo da quien administra el correo."
            maxLength={200}
            valor={servidor}
            cambiar={setServidor}
          />
        </div>
        <Texto
          id="co-puerto"
          nombre="puerto"
          etiqueta="Puerto"
          inputMode="numeric"
          ayuda="Por lo general 993."
          valor={puerto}
          cambiar={setPuerto}
        />
      </div>
      <div className="grid gap-x-4 sm:grid-cols-2">
        <Texto
          id="co-usuario"
          nombre="usuario"
          etiqueta="Usuario"
          ayuda="Por lo general, la dirección completa."
          autoComplete="off"
          maxLength={200}
          valor={usuario}
          cambiar={setUsuario}
        />
        <div>
          <label htmlFor="co-clave" className={ETIQUETA}>
            Contraseña{" "}
            {config.tiene_clave && <span className="font-normal text-suave">(ya hay una guardada)</span>}
          </label>
          <div className="mt-1 flex gap-2">
            <input
              id="co-clave"
              name="clave"
              type={ver ? "text" : "password"}
              autoComplete="new-password"
              maxLength={200}
              required={!config.tiene_clave && activo}
              value={clave}
              onChange={(e) => setClave(e.target.value)}
              className={`${CLASE_CAMPO} mt-0`}
              aria-describedby="co-clave-ayuda"
            />
            <button
              type="button"
              onClick={() => setVer((v) => !v)}
              aria-pressed={ver}
              aria-controls="co-clave"
              className="shrink-0 rounded-md border border-borde bg-white px-3 text-sm hover:bg-fondo"
            >
              {ver ? "Ocultar" : "Mostrar"}
            </button>
          </div>
          <p id="co-clave-ayuda" className="mt-1 text-xs text-suave">
            {config.tiene_clave
              ? "Dejala vacía para mantener la guardada. Se guarda cifrada."
              : "Se guarda cifrada y no se vuelve a mostrar."}
          </p>
        </div>
      </div>
      <div className="grid gap-x-4 sm:grid-cols-2">
        <div>
          <label htmlFor="co-carpetas" className={ETIQUETA}>
            Carpetas
          </label>
          <textarea
            id="co-carpetas"
            name="carpetas"
            rows={4}
            maxLength={4000}
            value={carpetas}
            onChange={(e) => setCarpetas(e.target.value)}
            className={CLASE_CAMPO}
            aria-describedby="co-carpetas-ayuda"
          />
          <p id="co-carpetas-ayuda" className="mt-1 text-xs text-suave">
            Una por renglón, con el nombre exacto del correo. Por ejemplo «INBOX.PAGO FACIL» o «INBOX» (bandeja de
            entrada).
          </p>
        </div>
        <Texto
          id="co-hora"
          nombre="hora"
          etiqueta="Hora de la lectura diaria"
          type="time"
          valor={hora}
          cambiar={setHora}
        />
      </div>
      <label htmlFor="co-frases" className={ETIQUETA}>
        Frases que reconocen una liquidación
      </label>
      <textarea
        id="co-frases"
        name="frases"
        rows={4}
        maxLength={6000}
        value={frases}
        onChange={(e) => setFrases(e.target.value)}
        className={CLASE_CAMPO}
        aria-describedby="co-frases-ayuda"
      />
      <p id="co-frases-ayuda" className="mt-1 text-xs text-suave">
        Una por renglón. Se toma el correo si el remitente o el asunto contiene alguna, sin importar
        mayúsculas ni acentos. Por ejemplo, el remitente «notificaciones@sibs.com.ar» o «Envío recaudación
        diario». Vacío: se toman todos los correos de las carpetas.
      </p>
      <label className="mt-4 flex items-center gap-2 text-sm">
        <input type="checkbox" name="activo" checked={activo} onChange={(e) => setActivo(e.target.checked)} />
        Leer el correo todos los días a la hora indicada
      </label>
    </Accion>
  );
}

/** Entra al correo con lo guardado y avisa si anduvo (no trae nada). */
export function ProbarCorreo() {
  return (
    <Accion
      accion={probarCorreo}
      ocultos={{}}
      texto="Probar conexión"
      titulo="Probar la conexión con el correo"
      descripcion="1908 entra al correo con el usuario y la contraseña guardados y te dice si pudo. No trae ni cambia nada."
      textoConfirmar="Probar"
    />
  );
}

/** Lee el correo en el momento, sin esperar a la lectura diaria. */
export function LeerCorreo() {
  return (
    <Accion
      accion={leerCorreo}
      ocultos={{}}
      texto="Leer ahora"
      titulo="Leer el correo ahora"
      descripcion="Trae los correos nuevos que coinciden con las frases configuradas y los deja en la bandeja. Puede tardar un poco."
      textoConfirmar="Leer"
      variante="principal"
    />
  );
}

/** Marca un correo de la bandeja como revisado o descartado, o lo vuelve a pendiente. */
export function RevisarCorreo({ mensaje }: { mensaje: MensajeCorreoApi }) {
  const quien = `el correo «${mensaje.asunto || "sin asunto"}»`;
  if (mensaje.estado !== "pendiente") {
    return (
      <Accion
        accion={revisarCorreo}
        ocultos={{ mensaje: mensaje.id, estado: "pendiente" }}
        texto="Volver a pendiente"
        accesible={quien}
        titulo={`Volver a pendiente ${quien}`}
        textoConfirmar="Volver a pendiente"
      />
    );
  }
  return (
    <>
      <Accion
        accion={revisarCorreo}
        ocultos={{ mensaje: mensaje.id, estado: "revisado" }}
        texto="Marcar revisada"
        accesible={quien}
        titulo={`Marcar revisada ${quien}`}
        descripcion="Marcala cuando ya cargaste la liquidación en 1908 (por ejemplo, en Tarjetas o en la conciliación)."
        observacion="opcional"
        etiquetaObservacion="Nota"
        textoConfirmar="Marcar revisada"
        variante="exito"
      />
      <Accion
        accion={revisarCorreo}
        ocultos={{ mensaje: mensaje.id, estado: "descartado" }}
        texto="Descartar"
        accesible={quien}
        titulo={`Descartar ${quien}`}
        descripcion="Para los correos que no son una liquidación. Queda en la bandeja como descartado."
        observacion="obligatoria"
        etiquetaObservacion="Por qué se descarta"
        textoConfirmar="Descartar"
        variante="peligro"
      />
    </>
  );
}
