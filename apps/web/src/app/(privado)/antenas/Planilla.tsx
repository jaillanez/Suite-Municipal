'use client';

import { useState, useTransition } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { Modal } from '@/components/Modal';
import { PorPaginas } from '@/components/PorPaginas';
import { type FilaPlanillaApi, type ImportacionApi, medida } from '@/lib/antenas';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO } from '@/lib/clases';

import { useAviso } from '../presupuesto/Avisos';
import { cargarPlanilla, revisarPlanilla } from './acciones';

/** Carga la planilla de torres: primero muestra qué trae y recién después guarda. */
export function Planilla() {
  const [abierto, setAbierto] = useState(false);
  const [archivo, setArchivo] = useState<File | null>(null);
  const [r, setR] = useState<ImportacionApi | null>(null);
  const [error, setError] = useState('');
  const [ocupado, iniciar] = useTransition();
  const avisar = useAviso();

  const cerrar = () => {
    setAbierto(false);
    setArchivo(null);
    setR(null);
    setError('');
  };
  const datos = () => {
    const d = new FormData();
    if (archivo) d.set('archivo', archivo);
    return d;
  };

  function revisar(f: File | null) {
    setArchivo(f);
    setR(null);
    setError('');
    if (!f) return;
    const d = new FormData();
    d.set('archivo', f);
    iniciar(async () => {
      const x = await revisarPlanilla(d);
      if (x.ok) setR(x.datos);
      else setError(x.mensaje);
    });
  }

  function guardar() {
    iniciar(async () => {
      const x = await cargarPlanilla(datos());
      if (!x.ok) {
        setError(x.mensaje);
        return;
      }
      cerrar();
      avisar(x.mensaje);
    });
  }

  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className={`${CLASE_BOTON_SECUNDARIO} bg-white`}>
        Cargar planilla
      </button>
      <Modal abierto={abierto} alCerrar={cerrar} idTitulo="planilla-antenas" titulo="Cargar planilla de torres" ancho="52rem">
        <p className="mt-2 text-sm text-suave">
          La planilla de Excel que baja el sistema de la empresa. Las torres que ya están cargadas no se cambian.
        </p>
        <div className="mt-3">
          <label htmlFor="planilla-archivo" className="text-sm font-medium">
            Planilla
          </label>
          <CampoArchivo id="planilla-archivo" accept=".xlsx,.xls" onChange={(e) => revisar(e.target.files?.[0] ?? null)} />
        </div>
        <div aria-live="polite" className="mt-3 text-sm">
          {ocupado && !r && <p>Leyendo la planilla…</p>}
          {error && (
            <p role="alert" className="text-error">
              {error}
            </p>
          )}
          {r && (
            <>
              <p className="font-medium" data-testid="resumen-planilla">
                {r.nuevas.length === 1 ? '1 torre nueva' : `${r.nuevas.length} torres nuevas`}, {r.repetidas} ya cargadas
                {r.con_problemas.length > 0 && `, ${r.con_problemas.length} con errores`}.
              </p>
              {r.con_problemas.length > 0 && <Filas titulo="No se cargan" filas={r.con_problemas} conProblemas />}
              {r.nuevas.length > 0 && <Filas titulo="Se cargan" filas={r.nuevas} />}
            </>
          )}
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={cerrar} className={CLASE_BOTON_SECUNDARIO}>
            Cancelar
          </button>
          <button type="button" onClick={guardar} disabled={ocupado || !r?.nuevas.length} className={CLASE_BOTON_PRINCIPAL}>
            {ocupado && r ? 'Cargando…' : 'Cargar las nuevas'}
          </button>
        </div>
      </Modal>
    </>
  );
}

function Filas({ titulo, filas, conProblemas = false }: { titulo: string; filas: FilaPlanillaApi[]; conProblemas?: boolean }) {
  return (
    <section className="mt-3">
      <h3 className="font-medium">{titulo}</h3>
      <PorPaginas
        porPagina={conProblemas ? 3 : 6}
        className="mt-1 divide-y divide-borde rounded-md border border-borde"
        renglones={filas.map((f) => (
          <li key={f.renglon} className="px-3 py-1.5">
            <span className="font-medium">{f.codigo || `Renglón ${f.renglon}`}</span> · {f.titular || 'Sin titular'}
            <span className="block text-xs text-suave">
              {f.domicilio}
              {!conProblemas && ` · ${f.tipo || 'falta el tipo'} · ${f.altura ? `${medida(f.altura)} m` : 'falta la altura'}`}
            </span>
            {f.problemas.map((p) => (
              <span key={p} className="block text-xs text-error">
                {p}
              </span>
            ))}
          </li>
        ))}
      />
    </section>
  );
}
