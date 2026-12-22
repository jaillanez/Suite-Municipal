'use client';

import { useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/components/Modal';
import { centavos, importeParaCampo, RESULTADOS, type EstadoGastoApi, type FormaApi, type SaldoApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../presupuesto/Accion';
import {
  anularPreventiva,
  darFactibilidad,
  dictaminar,
  emitirPreventiva,
  intervenir,
  registrarDecreto,
} from './acciones';

export const ETIQUETA = 'mt-4 block text-sm font-medium';

export function Fojas({
  id,
  minimo = 1,
  inicial = '1',
  etiqueta = 'Fojas que ocupa',
}: {
  id: string;
  minimo?: number;
  inicial?: string;
  etiqueta?: string;
}) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        {etiqueta}
      </label>
      <input
        id={id}
        name="fojas"
        inputMode="numeric"
        pattern="\d{1,3}"
        required
        defaultValue={inicial}
        aria-describedby={minimo === 0 ? `${id}-ayuda` : undefined}
        className={`${CLASE_CAMPO} max-w-32`}
      />
      {minimo === 0 && (
        <p id={`${id}-ayuda`} className="mt-1 text-xs text-suave">
          0 si va sobre la misma hoja de la preventiva, como hoy.
        </p>
      )}
    </>
  );
}

/** Renglones de la preventiva: partida e importe. Arranca con uno por el total adjudicado. */
function Lineas({ saldos, total }: { saldos: SaldoApi[]; total: string }) {
  const [filas, setFilas] = useState([{ clave: 0, importe: importeParaCampo(total) }]);
  const [importes, setImportes] = useState<Record<number, string>>({ 0: importeParaCampo(total) });
  const objetivo = centavos(total);
  const suma = filas.reduce<number | null>((acc, f) => {
    const c = centavos(importes[f.clave] ?? '');
    return acc === null || c === null ? null : acc + c;
  }, 0);
  return (
    <fieldset className="mt-4">
      <legend className="text-sm font-medium">Partidas</legend>
      <p className="text-xs text-suave">Los importes tienen que sumar lo adjudicado: {pesos(total)}.</p>
      <div className="mt-2 space-y-3">
        {filas.map((f, n) => (
          <div key={f.clave} className="grid gap-2 sm:grid-cols-[1fr_11rem_auto] sm:items-end">
            <div>
              <label htmlFor={`pv-partida-${f.clave}`} className="block text-sm">
                Partida {filas.length > 1 ? n + 1 : ''}
              </label>
              <select
                id={`pv-partida-${f.clave}`}
                name={`partida_${f.clave}`}
                required
                defaultValue=""
                className={CLASE_CAMPO}
              >
                <option value="" disabled>
                  Elegí la partida
                </option>
                {saldos.map((s) => (
                  <option key={s.partida} value={s.partida}>
                    {s.partida_formateada} · {s.descripcion} (saldo {pesos(s.saldo)})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor={`pv-importe-${f.clave}`} className="block text-sm">
                Importe
              </label>
              <input
                id={`pv-importe-${f.clave}`}
                name={`importe_${f.clave}`}
                inputMode="decimal"
                required
                value={importes[f.clave] ?? ''}
                onChange={(e) => setImportes({ ...importes, [f.clave]: e.target.value })}
                className={`${CLASE_CAMPO} text-right`}
              />
            </div>
            {filas.length > 1 && (
              <button
                type="button"
                onClick={() => setFilas(filas.filter((x) => x.clave !== f.clave))}
                className="rounded-md border border-error/40 px-3 py-2 text-sm text-error"
              >
                Quitar<span className="sr-only"> la partida {n + 1}</span>
              </button>
            )}
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => {
            const clave = Math.max(...filas.map((x) => x.clave)) + 1;
            setFilas([...filas, { clave, importe: '' }]);
            setImportes({ ...importes, [clave]: '' });
          }}
          className={CLASE_BOTON_SECUNDARIO}
        >
          Agregar otra partida
        </button>
        <p className={`text-sm ${suma !== null && suma === objetivo ? 'text-exito' : 'text-suave'}`} aria-live="polite">
          {suma === null ? 'Revisá los importes.' : `Suma: ${pesos((suma / 100).toFixed(2))}`}
        </p>
      </div>
    </fieldset>
  );
}

export function EmitirPreventiva({
  estado,
  formas,
  saldos,
  numero,
}: {
  estado: EstadoGastoApi;
  formas: FormaApi[];
  saldos: SaldoApi[];
  numero: number;
}) {
  return (
    <Accion
      accion={emitirPreventiva}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Emitir preventiva"
      titulo="Imputación preventiva"
      descripcion={`Se emite con el n.º ${numero} y se agrega al expediente. Solo se puede afectar una partida con saldo.`}
      textoConfirmar="Emitir"
      variante="principal"
      ancho="48rem"
    >
      <label htmlFor="pv-forma" className={ETIQUETA}>
        Forma de contratación
      </label>
      <select
        id="pv-forma"
        name="forma"
        required
        defaultValue={formas.length === 1 ? formas[0]?.id : ''}
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí la forma de contratación
        </option>
        {formas.map((f) => (
          <option key={f.id} value={f.id}>
            {f.nombre}
          </option>
        ))}
      </select>
      {saldos.length === 0 ? (
        <p className="mt-4 text-sm text-error">No hay partidas con crédito vigente cargado para este año.</p>
      ) : (
        <Lineas saldos={saldos} total={estado.total_adjudicado} />
      )}
      <Fojas id="pv-fojas" />
    </Accion>
  );
}

export function AnularPreventiva({ estado }: { estado: EstadoGastoApi }) {
  const p = estado.preventiva;
  if (!p) return null;
  return (
    <Accion
      accion={anularPreventiva}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Anular preventiva"
      titulo={`Anular la preventiva n.º ${p.numero}/${p.anio}`}
      descripcion="Se libera el saldo de sus partidas y queda constancia en el expediente. Después se puede emitir otra."
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function DarFactibilidad({ estado }: { estado: EstadoGastoApi }) {
  const p = estado.preventiva;
  if (!p) return null;
  return (
    <Accion
      accion={darFactibilidad}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Dar factibilidad financiera"
      titulo="Factibilidad financiera"
      descripcion={`«Con el visto bueno de la Secretaría de Hacienda, se informa que existe factibilidad financiera para las presentes actuaciones» (preventiva n.º ${p.numero}/${p.anio} por ${pesos(p.importe)}).`}
      textoConfirmar="Dar factibilidad"
      variante="exito"
    >
      <Fojas id="fa-fojas" minimo={0} inicial="0" />
    </Accion>
  );
}

export function Intervenir({ estado, numero }: { estado: EstadoGastoApi; numero: number }) {
  return (
    <Accion
      accion={intervenir}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Registrar intervención"
      titulo="Intervención preventiva de Auditoría"
      descripcion={`Se registra con el n.º ${numero} y se agrega al expediente.`}
      textoConfirmar="Registrar"
      variante="principal"
      ancho="40rem"
    >
      <label htmlFor="in-resultado" className={ETIQUETA}>
        Dictamen
      </label>
      <select id="in-resultado" name="resultado" required defaultValue="" className={CLASE_CAMPO}>
        <option value="" disabled>
          Elegí el dictamen
        </option>
        {RESULTADOS.map((r) => (
          <option key={r.valor} value={r.valor}>
            {r.etiqueta}
          </option>
        ))}
      </select>
      <label htmlFor="in-obs" className={ETIQUETA}>
        Observaciones previas al dictamen{' '}
        <span className="font-normal text-suave">(obligatorias si no es favorable)</span>
      </label>
      <textarea id="in-obs" name="observaciones" rows={4} maxLength={4000} className={CLASE_CAMPO} />
      <Fojas id="in-fojas" />
    </Accion>
  );
}

export function Dictaminar({ estado }: { estado: EstadoGastoApi }) {
  return (
    <Accion
      accion={dictaminar}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Registrar dictamen"
      titulo="Dictamen de Asesoría Letrada"
      textoConfirmar="Registrar"
      variante="principal"
      ancho="40rem"
    >
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">¿Corresponde continuar el trámite?</legend>
        <div className="mt-2 flex gap-4 text-sm">
          <label className="flex items-center gap-2">
            <input type="radio" name="conforme" value="si" required /> Sí, corresponde
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" name="conforme" value="no" /> No corresponde
          </label>
        </div>
      </fieldset>
      <label htmlFor="di-texto" className={ETIQUETA}>
        Texto del dictamen
      </label>
      <textarea id="di-texto" name="texto" rows={5} required minLength={10} maxLength={4000} className={CLASE_CAMPO} />
      <Fojas id="di-fojas" />
    </Accion>
  );
}

export function RegistrarDecreto({ estado, hoy }: { estado: EstadoGastoApi; hoy: string }) {
  return (
    <Accion
      accion={registrarDecreto}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Registrar decreto"
      titulo="Decreto que autoriza el gasto"
      descripcion={`Autoriza el gasto ${estado.proveedores.map((p) => `a favor de ${p.nombre} por ${pesos(p.total)}`).join('; ')}. Escribí el número que le dio el registro de decretos.`}
      textoConfirmar="Registrar"
      variante="exito"
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="de-numero" className={ETIQUETA}>
            Número de decreto
          </label>
          <input id="de-numero" name="numero" inputMode="numeric" pattern="\d{1,6}" required className={CLASE_CAMPO} />
        </div>
        <div>
          <label htmlFor="de-fecha" className={ETIQUETA}>
            Fecha
          </label>
          <CampoFecha id="de-fecha" name="fecha" required max={hoy} defaultValue={hoy} className={CLASE_CAMPO} />
        </div>
      </div>
      <Fojas id="de-fojas" />
    </Accion>
  );
}
