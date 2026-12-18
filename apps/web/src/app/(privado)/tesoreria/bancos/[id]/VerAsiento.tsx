'use client';

import { useState } from 'react';

import { CLASE_BOTON_SECUNDARIO, Modal } from '@/components/Modal';
import type { AsientoMovimientoApi, MovimientoApi } from '@/lib/bancos';
import { sumar } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { leerAsientoMovimiento } from '../../acciones-fondos';

type Estado =
  | { cargando: true }
  | { cargando: false; ok: true; datos: AsientoMovimientoApi }
  | { cargando: false; ok: false; mensaje: string };

interface Fila {
  cuenta: string;
  detalle: string;
  debe: string;
  haber: string;
}

/** El concepto del movimiento es un botón: abre una ventana con su asiento contable. */
export function VerAsiento({ movimiento }: { movimiento: MovimientoApi }) {
  const [abierto, setAbierto] = useState(false);
  const [estado, setEstado] = useState<Estado>({ cargando: true });
  const idTitulo = `asiento-${movimiento.id}`;

  async function abrir() {
    setAbierto(true);
    setEstado({ cargando: true });
    const r = await leerAsientoMovimiento(movimiento.id);
    setEstado(
      r.ok ? { cargando: false, ok: true, datos: r.datos } : { cargando: false, ok: false, mensaje: r.mensaje },
    );
  }

  return (
    <>
      <button
        type="button"
        onClick={abrir}
        className={`block text-left underline decoration-borde underline-offset-2 hover:decoration-marca-600 print:no-underline ${movimiento.anulado ? 'line-through' : ''}`}
        title="Ver el asiento contable"
      >
        {movimiento.concepto}
      </button>
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        titulo="Asiento contable"
        idTitulo={idTitulo}
        ancho="44rem"
      >
        <p className="mt-1 text-sm text-suave">
          {fechaCalendario(movimiento.fecha)} · {movimiento.concepto} · {pesos(movimiento.importe_con_signo)}
        </p>
        <div className="mt-4 text-sm">
          <Contenido estado={estado} />
        </div>
        <div className="mt-5 flex justify-end">
          <button type="button" onClick={() => setAbierto(false)} className={CLASE_BOTON_SECUNDARIO}>
            Cerrar
          </button>
        </div>
      </Modal>
    </>
  );
}

function Contenido({ estado }: { estado: Estado }) {
  if (estado.cargando) return <p className="text-suave">Cargando el asiento…</p>;
  if (!estado.ok)
    return (
      <p role="alert" className="text-error">
        {estado.mensaje}
      </p>
    );
  const a = estado.datos;
  if (a.estado === 'sin_asiento')
    return (
      <p className="rounded-md border border-borde bg-fondo p-3">
        Este movimiento no tiene asiento contable. {a.motivo}
      </p>
    );
  if (a.estado === 'diario' && a.diario) {
    const d = a.diario;
    return (
      <>
        <p>
          <strong>
            Asiento n.º {d.numero}/{d.ejercicio}
          </strong>{' '}
          del libro diario, del {fechaCalendario(d.fecha)} ({d.origen_etiqueta.toLowerCase()}).
          {d.anulado && <span className="text-error"> Anulado.</span>}
        </p>
        <p className="text-suave">{d.concepto}</p>
        {a.motivo && <p className="mt-2 text-amber-900">{a.motivo}</p>}
        <TablaAsiento
          filas={d.lineas.map((l) => ({ cuenta: l.cuenta, detalle: l.detalle, debe: l.debe, haber: l.haber }))}
        />
      </>
    );
  }
  const lineas = a.propuesto ?? [];
  return (
    <>
      <p>
        <strong>Asiento propuesto:</strong> todavía no pasó al libro diario. Contaduría lo pasa desde Contabilidad →
        Asientos de Tesorería.
      </p>
      {a.faltan.length > 0 && (
        <p className="mt-2 text-amber-900">
          Falta vincular la cuenta contable de: {a.faltan.join(', ')} (en Tesorería → Configuración).
        </p>
      )}
      {a.aviso && <p className="mt-2 text-amber-900">{a.aviso}</p>}
      <TablaAsiento
        filas={lineas.map((l) => ({
          cuenta: l.cuenta ?? 'Sin vincular',
          detalle: l.que,
          debe: l.debe,
          haber: l.haber,
        }))}
      />
    </>
  );
}

function TablaAsiento({ filas }: { filas: Fila[] }) {
  return (
    <div className="mt-3 overflow-x-auto">
      <table className="w-full">
        <thead className="bg-fondo text-left">
          <tr>
            <th scope="col" className="px-3 py-2">
              Cuenta
            </th>
            <th scope="col" className="px-3 py-2 text-right">
              Debe
            </th>
            <th scope="col" className="px-3 py-2 text-right">
              Haber
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-borde">
          {filas.map((f, i) => (
            <tr key={i}>
              <td className="px-3 py-2">
                <span className="block">{f.cuenta}</span>
                {f.detalle && <span className="block text-xs text-suave">{f.detalle}</span>}
              </td>
              <td className="px-3 py-2 text-right whitespace-nowrap">{Number(f.debe) ? pesos(f.debe) : ''}</td>
              <td className="px-3 py-2 text-right whitespace-nowrap">{Number(f.haber) ? pesos(f.haber) : ''}</td>
            </tr>
          ))}
        </tbody>
        <tfoot className="border-t border-borde font-semibold">
          <tr>
            <td className="px-3 py-2">Total</td>
            <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(sumar(filas.map((f) => f.debe)))}</td>
            <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(sumar(filas.map((f) => f.haber)))}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
