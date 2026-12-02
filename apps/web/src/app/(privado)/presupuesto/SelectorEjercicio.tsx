import { claseEstado, type EjercicioApi, porcentaje } from '@/lib/presupuesto';

/** Muestra el ejercicio elegido y permite cambiar a otro (formulario GET, sin JavaScript). */
export function SelectorEjercicio({
  ejercicios,
  elegido,
  extra = {},
}: {
  ejercicios: EjercicioApi[];
  elegido: EjercicioApi;
  extra?: Record<string, string>;
}) {
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-borde bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="flex flex-wrap items-center gap-2">
          <span className="text-lg font-semibold">Anteproyecto {elegido.anio}</span>
          <span className={claseEstado(elegido.estado)}>{elegido.estado_etiqueta}</span>
        </p>
        <p className="mt-1 text-sm text-suave">
          Pauta general: {porcentaje(elegido.pauta_porcentaje)} sobre el crédito vigente {elegido.anio - 1}
          {elegido.version > 0 && ` · Versión cerrada: ${elegido.version}`}
        </p>
      </div>
      {ejercicios.length > 1 && (
        <form className="flex items-end gap-2">
          {Object.entries(extra).map(([k, v]) => (
            <input key={k} type="hidden" name={k} value={v} />
          ))}
          <div>
            <label htmlFor="sel-anio" className="block text-sm font-medium">
              Ejercicio
            </label>
            <select
              id="sel-anio"
              name="anio"
              defaultValue={String(elegido.anio)}
              className="mt-1 rounded-md border border-borde bg-white px-3 py-2"
            >
              {ejercicios.map((e) => (
                <option key={e.anio} value={e.anio}>
                  {e.anio} ({e.estado_etiqueta.toLowerCase()})
                </option>
              ))}
            </select>
          </div>
          <button type="submit" className="rounded-md border border-borde bg-white px-3 py-2 text-sm hover:bg-fondo">
            Ver
          </button>
        </form>
      )}
    </div>
  );
}
