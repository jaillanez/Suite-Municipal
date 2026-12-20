"use client";

import { ChevronDown, ChevronRight } from "lucide-react";
import { type ReactNode, useState, useSyncExternalStore } from "react";

import { fechaCalendario } from "@/lib/fechas";
import { pesos } from "@/lib/presupuesto";

/** «Expandir todo» de la conciliación: se recuerda en este navegador (como en el libro banco). */
const CLAVE = "conciliacion-expandir-todo";
const EVENTO = "conciliacion-expandir-todo";

function suscribir(aviso: () => void) {
  window.addEventListener("storage", aviso);
  window.addEventListener(EVENTO, aviso);
  return () => {
    window.removeEventListener("storage", aviso);
    window.removeEventListener(EVENTO, aviso);
  };
}

function useTodoAbierto(): boolean {
  return useSyncExternalStore(
    suscribir,
    () => localStorage.getItem(CLAVE) === "1",
    () => false,
  );
}

export function ExpandirTodo() {
  const todo = useTodoAbierto();
  return (
    <label className="inline-flex items-center gap-2 text-sm print:hidden">
      <input
        type="checkbox"
        checked={todo}
        onChange={(e) => {
          localStorage.setItem(CLAVE, e.target.checked ? "1" : "0");
          window.dispatchEvent(new Event(EVENTO));
        }}
        className="size-4"
      />
      Expandir todo (abrir todos los días)
    </label>
  );
}

/**
 * Un día de una lista de la conciliación: la fila del día (fecha, cantidad, lo que entra y lo que
 * sale) con su flecha, y debajo sus filas. Cerrado esconde las filas; al imprimir sale abierto.
 */
export function DiaPlegable({
  fecha,
  cantidad,
  entra,
  sale,
  columnas,
  abiertoAlEmpezar,
  children,
}: {
  fecha: string;
  cantidad: number;
  entra: string;
  sale: string;
  columnas: number;
  abiertoAlEmpezar: boolean;
  children: ReactNode;
}) {
  const todo = useTodoAbierto();
  const [abierto, setAbierto] = useState(abiertoAlEmpezar);
  const visible = todo || abierto;
  const Flecha = visible ? ChevronDown : ChevronRight;
  return (
    <tbody
      className={`divide-y divide-borde border-t-2 border-borde ${visible ? "" : "dia-cerrado"}`}
    >
      <tr className="bg-marca-50">
        <th
          scope="rowgroup"
          colSpan={columnas - 1}
          className="px-2 py-1.5 text-left font-semibold"
        >
          <button
            type="button"
            onClick={() => setAbierto((a) => !a)}
            aria-expanded={visible}
            className="inline-flex items-center gap-1.5"
          >
            <Flecha aria-hidden className="size-4 print:hidden" />
            {fechaCalendario(fecha)}
            <span className="text-xs font-normal text-suave">
              ({cantidad} {cantidad === 1 ? "movimiento" : "movimientos"})
            </span>
          </button>
        </th>
        <td className="px-2 py-1.5 text-right text-xs whitespace-nowrap">
          {Number(entra) !== 0 && (
            <span className="block text-exito">Entra {pesos(entra)}</span>
          )}
          {Number(sale) !== 0 && (
            <span className="block text-error">
              Sale {pesos(sale.replace("-", ""))}
            </span>
          )}
        </td>
      </tr>
      {children}
    </tbody>
  );
}
