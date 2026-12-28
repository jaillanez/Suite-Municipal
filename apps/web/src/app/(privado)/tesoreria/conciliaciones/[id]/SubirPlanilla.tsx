"use client";

import { useRef, useState, useTransition } from "react";

import { CampoArchivo } from "@/components/CampoArchivo";
import {
  CLASE_BOTON_PRINCIPAL,
  CLASE_BOTON_SECUNDARIO,
  Modal,
} from "@/components/Modal";
import type { PlanillaConciliacionApi } from "@/lib/bancos";
import { sumar } from "@/lib/bancos";
import { fechaCalendario } from "@/lib/fechas";
import { pesos } from "@/lib/presupuesto";

import { useAviso } from "../../../presupuesto/Avisos";
import { conciliarPlanilla, revisarPlanilla } from "../../acciones-fondos";
import { Partes } from "./CobrosArmados";

const POR_PAGINA = 8;

/**
 * Concilia con el Excel en el que Tesorería ya emparejó los cobros del libro con sus depósitos.
 * Primero se revisa (no guarda nada) y después se confirma: el archivo se vuelve a leer al conciliar.
 */
export function SubirPlanilla({
  extracto,
  desde,
}: {
  extracto: string;
  desde: string;
}) {
  const [abierto, setAbierto] = useState(false);
  const [leida, setLeida] = useState<PlanillaConciliacionApi | null>(null);
  const [elegidos, setElegidos] = useState<string[]>([]);
  const [pagina, setPagina] = useState(0);
  const [error, setError] = useState("");
  const [ocupado, empezar] = useTransition();
  const formulario = useRef<HTMLFormElement>(null);
  const avisar = useAviso();

  const olvidar = () => {
    setLeida(null);
    setElegidos([]);
    setPagina(0);
    setError("");
  };
  const cerrar = () => {
    setAbierto(false);
    olvidar();
  };
  const enviar = () => {
    if (!formulario.current) return;
    const datos = new FormData(formulario.current);
    setError("");
    empezar(async () => {
      if (leida === null) {
        const r = await revisarPlanilla(datos);
        if (!r.ok) {
          setError(r.mensaje);
          return;
        }
        setLeida(r.planilla);
        setElegidos(r.planilla.propuestos.map((x) => x.cobro.id));
        return;
      }
      datos.set("cobros", elegidos.join(","));
      const r = await conciliarPlanilla(datos);
      if (!r.ok) {
        setError(r.mensaje);
        return;
      }
      cerrar();
      avisar(r.mensaje);
    });
  };

  const propuestos = leida?.propuestos ?? [];
  const paginas = Math.max(1, Math.ceil(propuestos.length / POR_PAGINA));
  const total = pesos(
    sumar(
      propuestos
        .filter((x) => elegidos.includes(x.cobro.id))
        .map((x) => x.cobro.importe),
    ),
  );
  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
      >
        Conciliar con planilla
      </button>
      <Modal
        abierto={abierto}
        alCerrar={cerrar}
        idTitulo="t-planilla"
        titulo="Conciliar con una planilla"
        ancho="52rem"
      >
        <form
          ref={formulario}
          onSubmit={(e) => {
            e.preventDefault();
            enviar();
          }}
        >
          <input type="hidden" name="extracto" value={extracto} />
          <p className="mt-2 text-sm text-suave">
            Subí el Excel donde ya anotaste qué depósitos forman cada cobro,
            aunque sean de otro mes. No agrega nada al libro: solo concilia lo
            que ya está cargado, y primero te lo muestra.
          </p>
          <label
            htmlFor="pl-archivo"
            className="mt-3 block text-sm font-medium"
          >
            Planilla de Excel
          </label>
          <CampoArchivo
            id="pl-archivo"
            name="archivo"
            required
            accept=".xlsx,.xls,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
            onChange={olvidar}
          />
          {leida === null && (
            <div className="mt-3 text-sm">
              <p>Se leen todas las hojas. Las columnas, desde la primera:</p>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                <li>
                  <strong>Cobros en varios depósitos</strong> (Plus Pago): fecha
                  del libro, fecha del banco, importe del depósito. Ejemplo:
                  13/01/2026 · 12/01/2026 · 851.351,39
                </li>
                <li>
                  <strong>Cobros con la comisión descontada</strong> (Rapipago):
                  fecha del libro, importe del libro, importe del banco, fecha
                  del banco. Ejemplo: 27/01/2026 · 7.200,00 · 6.943,00 ·
                  02/02/2026
                </li>
              </ul>
            </div>
          )}
          {leida !== null && (
            <section aria-labelledby="t-pl-res" className="mt-4 text-sm">
              <h3 id="t-pl-res" className="font-semibold">
                {propuestos.length === 0
                  ? "No hay cobros para conciliar"
                  : `Cobros que coinciden (${propuestos.length})`}
              </h3>
              {leida.ya_conciliados > 0 && (
                <p className="mt-1 text-suave">
                  {leida.ya_conciliados === 1
                    ? "Otro cobro de la planilla ya estaba conciliado."
                    : `Otros ${leida.ya_conciliados} cobros de la planilla ya estaban conciliados.`}
                </p>
              )}
              {leida.avisos.length > 0 && (
                <details
                  open={leida.avisos.length <= 3}
                  className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-amber-900"
                >
                  <summary className="cursor-pointer font-medium">
                    Para revisar ({leida.avisos.length})
                  </summary>
                  <ul className="mt-1 list-disc pl-5">
                    {leida.avisos.map((x, i) => (
                      <li key={i}>{x}</li>
                    ))}
                  </ul>
                </details>
              )}
              <ul className="mt-2 divide-y divide-borde rounded-md border border-borde empty:hidden">
                {propuestos
                  .slice(pagina * POR_PAGINA, (pagina + 1) * POR_PAGINA)
                  .map((x) => (
                    <li
                      key={x.cobro.id}
                      className="flex items-start gap-2 px-3 py-2"
                    >
                      <input
                        type="checkbox"
                        className="mt-1"
                        aria-label={`Conciliar el cobro del ${fechaCalendario(x.cobro.fecha)} por ${pesos(x.cobro.importe)}`}
                        checked={elegidos.includes(x.cobro.id)}
                        onChange={() =>
                          setElegidos((l) =>
                            l.includes(x.cobro.id)
                              ? l.filter((i) => i !== x.cobro.id)
                              : [...l, x.cobro.id],
                          )
                        }
                      />
                      <details className="min-w-0 flex-1">
                        <summary className="cursor-pointer">
                          <span className="font-medium">
                            {fechaCalendario(x.cobro.fecha)} ·{" "}
                            {pesos(x.cobro.importe)}
                          </span>{" "}
                          <span className="text-suave">
                            {x.canal} ·{" "}
                            {x.partes.length === 1
                              ? "1 depósito"
                              : `${x.partes.length} depósitos`}
                            {x.es_comision
                              ? ` · comisión ${pesos(x.diferencia)}`
                              : ""}
                          </span>
                        </summary>
                        <Partes partes={x.partes} desde={desde} />
                        {!x.es_comision && Number(x.diferencia) !== 0 && (
                          <p className="text-xs text-suave">
                            Diferencia de {pesos(x.diferencia)} por redondeo del
                            libro.
                          </p>
                        )}
                      </details>
                      {x.corregidos.length > 0 && (
                        <ul className="max-w-56 text-xs text-amber-900">
                          {x.corregidos.map((c) => (
                            <li key={`${c.fecha}${c.planilla}`}>
                              {fechaCalendario(c.fecha)}: la planilla dice{" "}
                              {pesos(c.planilla)} y el banco, {pesos(c.banco)}.
                              Vale el del banco.
                            </li>
                          ))}
                        </ul>
                      )}
                    </li>
                  ))}
              </ul>
              {paginas > 1 && (
                <nav
                  aria-label="Páginas de la planilla"
                  className="mt-2 flex items-center justify-between gap-2"
                >
                  <button
                    type="button"
                    className={CLASE_BOTON_SECUNDARIO}
                    disabled={pagina === 0}
                    onClick={() => setPagina((p) => p - 1)}
                  >
                    Anterior
                  </button>
                  <span>
                    Página {pagina + 1} de {paginas}
                  </span>
                  <button
                    type="button"
                    className={CLASE_BOTON_SECUNDARIO}
                    disabled={pagina + 1 >= paginas}
                    onClick={() => setPagina((p) => p + 1)}
                  >
                    Siguiente
                  </button>
                </nav>
              )}
              {elegidos.length > 0 && (
                <p className="mt-2">
                  Marcados: <strong>{elegidos.length}</strong>, por{" "}
                  <strong>{total}</strong>. Se puede deshacer uno por uno.
                </p>
              )}
            </section>
          )}
          {error && (
            <p role="alert" className="mt-3 text-sm text-error">
              {error}
            </p>
          )}
          <div className="sticky bottom-0 -mx-5 -mb-5 mt-5 flex justify-end gap-2 bg-white px-5 pt-3 pb-5 max-sm:border-t max-sm:border-borde">
            <button
              type="button"
              onClick={cerrar}
              className={`${CLASE_BOTON_SECUNDARIO} max-sm:flex-1 max-sm:py-3`}
            >
              {leida !== null && propuestos.length === 0 ? "Cerrar" : "Cancelar"}
            </button>
            {(leida === null || propuestos.length > 0) && (
              <button
                type="submit"
                disabled={ocupado || (leida !== null && elegidos.length === 0)}
                className={`${CLASE_BOTON_PRINCIPAL} max-sm:flex-1 max-sm:py-3`}
              >
                {ocupado
                  ? "Procesando…"
                  : leida === null
                    ? "Revisar"
                    : elegidos.length === 1
                      ? "Conciliar 1 cobro"
                      : `Conciliar ${elegidos.length} cobros`}
              </button>
            )}
          </div>
        </form>
      </Modal>
    </>
  );
}
