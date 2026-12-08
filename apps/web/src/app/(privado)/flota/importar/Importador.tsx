'use client';

import { useId, useState, useTransition } from 'react';

import { CLASE_CAMPO } from '@/components/Modal';
import type { PreviaImportacionApi, ResultadoImportacionApi } from '@/lib/flota';

import { useAviso } from '../../presupuesto/Avisos';
import { importarPlanilla, previsualizarPlanilla } from '../acciones';

type Tipo = 'patrimonial' | 'poliza';

const ACCION_FILA: Record<string, string> = {
  creada: 'Unidad nueva (queda como borrador)',
  completada: 'Unidad existente: completa datos vacíos',
  importada: 'Se carga en la póliza',
};

/** Subir planilla → ver columnas → elegir a qué dato va cada una → probar → confirmar. */
export function Importador({ tipo, titulo, descripcion }: { tipo: Tipo; titulo: string; descripcion: string }) {
  const id = useId();
  const avisar = useAviso();
  const [pendiente, iniciar] = useTransition();
  const [error, setError] = useState('');
  const [previa, setPrevia] = useState<PreviaImportacionApi | null>(null);
  const [archivo, setArchivo] = useState('');
  const [mapeo, setMapeo] = useState<Record<string, string>>({});
  const [prueba, setPrueba] = useState<ResultadoImportacionApi | null>(null);

  function reiniciar() {
    setPrevia(null);
    setArchivo('');
    setMapeo({});
    setPrueba(null);
    setError('');
  }

  function leer(datos: FormData) {
    setError('');
    setPrueba(null);
    iniciar(async () => {
      const r = await previsualizarPlanilla(tipo, datos);
      if (!r.ok) {
        setError(r.mensaje);
        return;
      }
      setPrevia(r.previa);
      setArchivo(r.archivo);
      setMapeo(r.previa.mapeo_sugerido);
    });
  }

  function ejecutar(confirmar: boolean) {
    setError('');
    iniciar(async () => {
      const r = await importarPlanilla(tipo, archivo, mapeo, confirmar);
      if (!r.ok) {
        setError(r.mensaje);
        return;
      }
      if (confirmar) {
        avisar(
          `Se importó la ${titulo.toLowerCase()}: ${r.resultado.ok} fila(s) correctas` +
            (r.resultado.con_error ? `, ${r.resultado.con_error} con error.` : '.'),
        );
        reiniciar();
      } else {
        setPrueba(r.resultado);
      }
    });
  }

  return (
    <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby={`${id}-t`}>
      <h2 id={`${id}-t`} className="font-semibold">
        {titulo}
      </h2>
      <p className="mt-1 text-sm text-suave">{descripcion}</p>

      {!previa ? (
        <form
          className="mt-4 flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            leer(new FormData(e.currentTarget));
          }}
        >
          <div>
            <label htmlFor={`${id}-a`} className="block text-sm font-medium">
              Planilla (.xlsx, .xls o .csv, hasta 10 MB)
            </label>
            <input
              id={`${id}-a`}
              name="archivo"
              type="file"
              required
              accept=".xlsx,.xls,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel,text/csv"
              className="mt-1 block text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={pendiente}
            className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
          >
            {pendiente ? 'Leyendo…' : 'Leer planilla'}
          </button>
        </form>
      ) : (
        <div className="mt-4 space-y-4">
          <p className="text-sm">
            La planilla tiene {previa.total_filas} fila(s). Elegí en qué columna está cada dato; las que no uses dejalas en
            «No importar».
          </p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {Object.entries(previa.campos).map(([campo, etiqueta]) => (
              <div key={campo}>
                <label htmlFor={`${id}-${campo}`} className="text-sm font-medium">
                  {etiqueta}
                </label>
                <select
                  id={`${id}-${campo}`}
                  value={mapeo[campo] ?? ''}
                  onChange={(e) => {
                    setPrueba(null);
                    setMapeo((m) => {
                      const n = { ...m };
                      if (e.target.value) n[campo] = e.target.value;
                      else delete n[campo];
                      return n;
                    });
                  }}
                  className={CLASE_CAMPO}
                >
                  <option value="">No importar</option>
                  {previa.encabezados.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>

          {previa.muestra.length > 0 && (
            <details>
              <summary className="cursor-pointer text-sm">Ver las primeras {previa.muestra.length} filas</summary>
              <div className="mt-2 overflow-x-auto">
                <table className="text-xs">
                  <thead className="text-left text-suave">
                    <tr>
                      {previa.encabezados.map((h) => (
                        <th key={h} className="py-1 pr-3 font-medium whitespace-nowrap">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {previa.muestra.map((f, i) => (
                      <tr key={i} className="border-t border-borde">
                        {previa.encabezados.map((h) => (
                          <td key={h} className="py-1 pr-3 whitespace-nowrap">
                            {f[h]}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}

          {prueba && (
            <div className="rounded-md border border-borde bg-fondo p-3 text-sm">
              <p className="font-medium">
                Prueba (todavía no se guardó nada): {prueba.ok} fila(s) correctas, {prueba.con_error} con error
                {tipo === 'poliza' && `, ${prueba.unidades_completadas} unidad(es) se completarían con datos de la póliza`}.
              </p>
              <div className="mt-2 max-h-72 overflow-auto">
                <table className="w-full text-xs">
                  <thead className="text-left text-suave">
                    <tr>
                      <th className="py-1 pr-3 font-medium">Fila</th>
                      <th className="py-1 pr-3 font-medium">Patente</th>
                      <th className="py-1 pr-3 font-medium">Resultado</th>
                    </tr>
                  </thead>
                  <tbody>
                    {prueba.filas.map((f) => (
                      <tr key={f.fila} className="border-t border-borde">
                        <td className="py-1 pr-3">{f.fila}</td>
                        <td className="py-1 pr-3">{f.dominio ?? '—'}</td>
                        <td className={`py-1 pr-3 ${f.ok ? '' : 'text-error'}`}>
                          {f.ok ? (ACCION_FILA[f.accion] ?? f.accion) : f.error}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={pendiente}
              onClick={() => ejecutar(false)}
              className="rounded-md border border-borde bg-white px-4 py-2 text-sm disabled:opacity-60"
            >
              {pendiente && !prueba ? 'Probando…' : 'Probar sin guardar'}
            </button>
            <button
              type="button"
              disabled={pendiente || !prueba || prueba.ok === 0}
              onClick={() => ejecutar(true)}
              title={!prueba ? 'Primero probá la importación' : undefined}
              className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              Importar {prueba ? `${prueba.ok} fila(s)` : ''}
            </button>
            <button type="button" disabled={pendiente} onClick={reiniciar} className="rounded-md px-4 py-2 text-sm underline">
              Elegir otra planilla
            </button>
          </div>
        </div>
      )}

      {error && (
        <p role="alert" className="mt-3 text-sm text-error">
          {error}
        </p>
      )}
    </section>
  );
}
