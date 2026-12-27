'use client';

import { useId, useState } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import type { RenglonApi } from '@/lib/antenas';
import { CLASE_CAMPO } from '@/lib/clases';
import { hoySanJuan, sumarDias } from '@/lib/fechas';

import { Accion } from '../../presupuesto/Accion';
import { registrarInspeccion } from '../acciones';

export function Inspeccionar(p: { id: string; controles: RenglonApi[]; dias: number; maximoMb: number }) {
  return (
    <Accion
      accion={registrarInspeccion}
      ocultos={{ id: p.id }}
      texto="Registrar inspección"
      titulo="Registrar inspección"
      textoConfirmar="Guardar"
      variante="principal"
      ancho="40rem"
    >
      <Campos {...p} />
    </Accion>
  );
}

function Campos({ controles, dias, maximoMb }: { controles: RenglonApi[]; dias: number; maximoMb: number }) {
  const id = useId();
  const [fallas, setFallas] = useState<string[]>([]);
  const [fecha, setFecha] = useState(hoySanJuan());
  return (
    <div className="mt-3 space-y-3 text-sm">
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={`${id}-fecha`} className="font-medium">
            Fecha
          </label>
          <CampoFecha id={`${id}-fecha`} name="fecha" value={fecha} alCambiar={setFecha} max={hoySanJuan()} required className={CLASE_CAMPO} />
        </div>
        <label className="font-medium">
          Quién inspeccionó
          <input name="inspector" required minLength={3} maxLength={120} className={`${CLASE_CAMPO} font-normal`} />
        </label>
      </div>
      <div className="divide-y divide-borde rounded-md border border-borde">
        {controles.map((c) => (
          <fieldset key={c.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
            <legend className="float-left font-medium">{c.texto}</legend>
            <span className="flex gap-4">
              {(['si', 'no'] as const).map((v) => (
                <label key={v} className="flex items-center gap-1.5">
                  <input
                    type="radio"
                    name={`control:${c.id}`}
                    value={v}
                    required
                    onChange={() => setFallas((x) => (v === 'no' ? [...x, c.id] : x.filter((y) => y !== c.id)))}
                  />
                  {v === 'si' ? 'Cumple' : 'No cumple'}
                </label>
              ))}
            </span>
          </fieldset>
        ))}
      </div>
      <label className="block font-medium">
        {fallas.length ? 'Qué hay que corregir' : 'Observaciones'}
        {!fallas.length && <span className="font-normal text-suave"> (opcional)</span>}
        <textarea name="observaciones" rows={2} maxLength={2000} required={fallas.length > 0} className={`${CLASE_CAMPO} font-normal`} />
      </label>
      {fallas.length > 0 && (
        <div>
          <label htmlFor={`${id}-plazo`} className="font-medium">
            Tiene tiempo hasta
          </label>
          <CampoFecha key={fecha} id={`${id}-plazo`} name="subsanar_hasta" defaultValue={fecha ? sumarDias(fecha, dias) : ''} className={CLASE_CAMPO} />
        </div>
      )}
      <div>
        <label htmlFor={`${id}-archivos`} className="font-medium">
          Acta y fotos <span className="font-normal text-suave">(opcional, PDF o foto, hasta {maximoMb} MB cada uno)</span>
        </label>
        <CampoArchivo id={`${id}-archivos`} name="archivos" accept="application/pdf,image/*" multiple />
      </div>
    </div>
  );
}
