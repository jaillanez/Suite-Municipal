'use client';

import { useId } from 'react';

import { CLASE_CAMPO } from '@/components/Modal';
import type { DatosInmuebleApi } from '@/lib/rentas';

import { Campo, Observaciones, REJILLA, Texto } from './Campos';
import { Ubicacion } from './Ubicacion';

type Valores = Partial<DatosInmuebleApi>;

/** Con `nueva` se escribe la nomenclatura; al modificar, no cambia. */
export function CamposInmueble({ valor, nueva = false }: { valor?: Valores; nueva?: boolean }) {
  const id = useId();
  return (
    <div className={REJILLA}>
      {nueva && (
        <Texto id={`${id}-nom`} name="nomenclatura" etiqueta="Nomenclatura catastral" maximo={30} modo="numeric" ancho />
      )}
      <Texto id={`${id}-dom`} name="domicilio" etiqueta="Calle y número" valor={valor?.domicilio} maximo={200} />
      <Texto id={`${id}-bar`} name="barrio" etiqueta="Barrio" valor={valor?.barrio} maximo={120} opcional />
      <Campo id={`${id}-tipo`} etiqueta="Edificado o baldío">
        <select id={`${id}-tipo`} name="tipo" defaultValue={valor?.tipo ?? ''} required className={CLASE_CAMPO}>
          <option value="" disabled>
            Elegí
          </option>
          <option value="edificado">Edificado</option>
          <option value="baldio">Baldío</option>
        </select>
      </Campo>
      <Campo id={`${id}-cat`} etiqueta="Categoría" opcional>
        <select id={`${id}-cat`} name="categoria" defaultValue={valor?.categoria ?? ''} className={CLASE_CAMPO}>
          <option value="">Sin definir</option>
          {['A', 'B', 'C', 'D', 'E', 'F'].map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </Campo>
      <Texto
        id={`${id}-sup`}
        name="superficie"
        etiqueta="Superficie en m²"
        valor={valor?.superficie?.replace('.', ',')}
        maximo={15}
        modo="decimal"
        opcional
      />
      <label className="flex items-center gap-2 self-end pb-2 text-sm">
        <input type="checkbox" name="propiedad_horizontal" defaultChecked={valor?.propiedad_horizontal} />
        Propiedad horizontal (PH)
      </label>
      <Ubicacion valor={valor && { latitud: valor.latitud ?? null, longitud: valor.longitud ?? null }} />
      <Observaciones id={`${id}-obs`} valor={valor?.observaciones} />
    </div>
  );
}
