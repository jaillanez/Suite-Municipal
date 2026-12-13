'use client';

import { Accion } from '../../presupuesto/Accion';
import { fijarConservacion } from '../acciones';

/** Mesa de Entradas carga los años que se conserva un tipo de trámite (o los sin tipo). */
export function EditarConservacion({ tipo, nombre, anios }: { tipo: string; nombre: string; anios: number | null }) {
  const campo = `conservacion-${tipo || 'sin-tipo'}`;
  return (
    <Accion
      accion={fijarConservacion}
      ocultos={{ tipo }}
      texto={anios === null ? 'Definir conservación' : 'Cambiar conservación'}
      accesible={`de ${nombre}`}
      titulo={`Plazo de conservación: ${nombre}`}
      descripcion="Años que se guarda el expediente después de archivado. El sistema muestra hasta cuándo conservarlo y cuáles ya cumplieron el plazo; no borra nada. Vacío: sin definir."
      textoConfirmar="Guardar"
    >
      <label htmlFor={campo} className="mt-4 block text-sm font-medium">
        Años <span className="font-normal text-suave">(vacío = sin definir)</span>
      </label>
      <input
        id={campo}
        name="anios"
        type="number"
        inputMode="numeric"
        min={1}
        max={100}
        defaultValue={anios ?? ''}
        className="mt-1 w-32 rounded-md border border-borde px-3 py-2"
      />
    </Accion>
  );
}
