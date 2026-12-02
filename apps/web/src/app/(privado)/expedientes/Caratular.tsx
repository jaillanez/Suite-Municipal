'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import type { OficinaApi } from '@/lib/expedientes';

import { Accion } from '../presupuesto/Accion';
import { caratular } from './acciones';

/** Mesa de Entradas registra la carátula con el número que da su sistema actual. */
export function Caratular({ oficinas, hoy }: { oficinas: OficinaApi[]; hoy: string }) {
  const anio = hoy.slice(0, 4);
  return (
    <Accion
      accion={caratular}
      ocultos={{}}
      texto="Registrar carátula"
      titulo="Registrar carátula de expediente"
      descripcion="Copiá los datos de la carátula. El número lo sigue dando Mesa de Entradas con su sistema actual."
      textoConfirmar="Registrar"
      variante="principal"
    >
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Número</legend>
        <div className="mt-1 grid grid-cols-3 gap-2">
          <div>
            <label htmlFor="c-numero" className="block text-xs text-suave">
              Número
            </label>
            <input id="c-numero" name="numero" inputMode="numeric" pattern="\d{1,7}" required className={CLASE_CAMPO} />
          </div>
          <div>
            <label htmlFor="c-letra" className="block text-xs text-suave">
              Letra
            </label>
            <input
              id="c-letra"
              name="letra"
              required
              maxLength={3}
              pattern="[A-Za-zÑñ]{1,3}"
              className={`${CLASE_CAMPO} uppercase`}
            />
          </div>
          <div>
            <label htmlFor="c-anio" className="block text-xs text-suave">
              Año
            </label>
            <input
              id="c-anio"
              name="anio"
              inputMode="numeric"
              pattern="\d{4}"
              required
              defaultValue={anio}
              className={CLASE_CAMPO}
            />
          </div>
        </div>
      </fieldset>
      <label htmlFor="c-fecha" className="mt-4 block text-sm font-medium">
        Fecha de la carátula
      </label>
      <input id="c-fecha" name="fecha_caratula" type="date" required max={hoy} defaultValue={hoy} className={CLASE_CAMPO} />
      <label htmlFor="c-iniciador" className="mt-4 block text-sm font-medium">
        Oficina iniciadora
      </label>
      <select id="c-iniciador" name="oficina_iniciadora" required defaultValue="" className={CLASE_CAMPO}>
        <option value="" disabled>
          Elegí una oficina
        </option>
        {oficinas
          .filter((o) => o.activa)
          .map((o) => (
          <option key={o.codigo} value={o.codigo}>
            {o.nombre}
          </option>
        ))}
      </select>
      <p className="mt-1 text-xs text-suave">El expediente queda en esta oficina para que agregue el pedido.</p>
      <label htmlFor="c-asunto" className="mt-4 block text-sm font-medium">
        Asunto
      </label>
      <textarea id="c-asunto" name="asunto" required minLength={5} maxLength={500} rows={3} className={CLASE_CAMPO} />
      <label htmlFor="c-fojas" className="mt-4 block text-sm font-medium">
        Fojas que ya tiene en papel <span className="font-normal text-suave">(opcional)</span>
      </label>
      <input
        id="c-fojas"
        name="fojas_iniciales"
        inputMode="numeric"
        pattern="\d{1,3}"
        defaultValue="0"
        aria-describedby="c-fojas-ayuda"
        className={`${CLASE_CAMPO} max-w-32`}
      />
      <p id="c-fojas-ayuda" className="mt-1 text-xs text-suave">
        Para un expediente que ya viene en trámite: la próxima actuación sigue desde ese folio. Si es nuevo, dejá 0.
      </p>
    </Accion>
  );
}
