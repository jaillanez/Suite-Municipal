import { CLASE_CAMPO } from '@/lib/clases';
import { CARDINALES, type CalleFilaApi } from '@/lib/comercio';

export function CamposCalle({ calle }: { calle?: CalleFilaApi }) {
  return (
    <>
      <label htmlFor="k-nombre" className="mt-4 block text-sm font-medium">
        Nombre
      </label>
      <input
        id="k-nombre"
        name="nombre"
        required
        maxLength={200}
        defaultValue={calle?.nombre}
        placeholder="Av. Libertador General San Martín"
        className={CLASE_CAMPO}
      />
      <label htmlFor="k-cardinal" className="mt-4 block text-sm font-medium">
        Cardinal
      </label>
      <select id="k-cardinal" name="cardinal" defaultValue={calle?.cardinal ?? 'SIN'} className={CLASE_CAMPO}>
        {Object.entries(CARDINALES).map(([valor, etiqueta]) => (
          <option key={valor} value={valor}>
            {etiqueta}
          </option>
        ))}
      </select>
      <p className="mt-1 text-xs text-suave">Cabot Este y Cabot Oeste son dos calles distintas.</p>
      {calle && (
        <label className="mt-3 flex items-center gap-2 text-sm">
          <input type="checkbox" name="activa" defaultChecked={calle.activa} /> Aparece en los formularios
        </label>
      )}
    </>
  );
}
