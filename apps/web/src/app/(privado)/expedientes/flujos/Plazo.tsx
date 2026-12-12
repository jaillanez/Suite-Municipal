'use client';

import { Accion } from '../../presupuesto/Accion';
import { fijarPlazo } from '../acciones';

/** Mesa de Entradas carga o cambia el plazo (días hábiles) de un paso del recorrido. */
export function EditarPlazo({
  flujo,
  orden,
  oficina,
  plazo,
}: {
  flujo: string;
  orden: number;
  oficina: string;
  plazo: number | null;
}) {
  const campo = `plazo-${flujo}-${orden}`;
  return (
    <Accion
      accion={fijarPlazo}
      ocultos={{ id: flujo, orden: String(orden) }}
      texto={plazo === null ? 'Poner plazo' : 'Cambiar plazo'}
      accesible={`del paso ${orden} (${oficina})`}
      titulo={`Plazo del paso ${orden}: ${oficina}`}
      descripcion="Días hábiles (lunes a viernes) que tiene la oficina desde que le llega el expediente. Los feriados todavía no se descuentan. Rige también para los expedientes que ya están en este paso. Vacío: sin plazo."
      textoConfirmar="Guardar"
    >
      <label htmlFor={campo} className="mt-4 block text-sm font-medium">
        Días hábiles <span className="font-normal text-suave">(vacío = sin plazo)</span>
      </label>
      <input
        id={campo}
        name="dias"
        type="number"
        inputMode="numeric"
        min={1}
        max={365}
        defaultValue={plazo ?? ''}
        className="mt-1 w-32 rounded-md border border-borde px-3 py-2"
      />
    </Accion>
  );
}
