import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import { fechaCalendario } from '@/lib/fechas';
import type { NormaApi } from '@/lib/rentas';

import { Accion } from '../../presupuesto/Accion';
import { borrarNorma, guardarNorma } from '../acciones';
import { accesoRentas, leer } from '../datos';

export const metadata: Metadata = { title: 'Valores de la OTA · Rentas' };

const ETIQUETA = 'mt-4 block text-sm font-medium';

export default async function PaginaValores() {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { opera } = acceso.datos;
  const normas = await leer<NormaApi[]>('/api/v1/rentas/normas', 'No pudimos cargar las normas.');
  if (!normas.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {normas.mensaje}
      </p>
    );
  }
  return (
    <section aria-labelledby="t-normas">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 id="t-normas" className="font-semibold">
            Normas con sus valores
          </h2>
          <p className="mt-1 text-sm text-suave">
            Cada valor rige desde la fecha de su norma y hasta que otra lo cambie. Si un decreto sube la UTM a mitad de
            año, se agrega como norma nueva con ese solo valor: lo anterior no se modifica.
          </p>
        </div>
        {opera && (
          <Accion
            accion={guardarNorma}
            ocultos={{ id: '' }}
            texto="Agregar norma"
            titulo="Agregar norma"
            variante="principal"
            textoConfirmar="Agregar"
          >
            <CamposNorma normas={normas.datos} />
          </Accion>
        )}
      </div>
      <ul className="mt-4 space-y-3">
        {normas.datos.map((n) => (
          <li key={n.id} className="rounded-lg border border-borde bg-white p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="font-medium">
                  {n.nombre}{' '}
                  <span
                    className={`ml-1 rounded-full border px-2 py-0.5 text-xs font-normal ${
                      n.confirmada ? 'border-exito/30 bg-green-50 text-exito' : 'border-amber-300 bg-amber-50 text-amber-900'
                    }`}
                  >
                    {n.confirmada ? 'Confirmada' : 'Sin confirmar'}
                  </span>
                </p>
                <p className="mt-1 text-sm text-suave">
                  Rige desde el {fechaCalendario(n.vigente_desde)} · {n.numero || 'Número sin cargar'}
                  {n.fecha_sancion && ` · Sancionada el ${fechaCalendario(n.fecha_sancion)}`} ·{' '}
                  {n.cantidad === 1 ? '1 valor' : `${n.cantidad} valores`}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link
                  href={`/rentas/valores/${n.id}`}
                  className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
                >
                  Ver valores<span className="sr-only"> de {n.nombre}</span>
                </Link>
                {opera && (
                  <Accion
                    accion={guardarNorma}
                    ocultos={{ id: n.id }}
                    texto="Modificar"
                    titulo={`Modificar ${n.nombre}`}
                    accesible={n.nombre}
                    textoConfirmar="Guardar"
                  >
                    <CamposNorma norma={n} normas={[]} />
                  </Accion>
                )}
                {opera && !n.confirmada && normas.datos.length > 1 && (
                  <Accion
                    accion={borrarNorma}
                    ocultos={{ id: n.id }}
                    texto="Borrar"
                    titulo={`Borrar ${n.nombre}`}
                    descripcion="Se borra la norma con todos sus valores. Vuelven a regir los de la norma anterior."
                    accesible={n.nombre}
                    variante="peligro"
                    textoConfirmar="Borrar"
                  />
                )}
              </div>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function CamposNorma({ norma, normas }: { norma?: NormaApi; normas: NormaApi[] }) {
  const p = `n-${norma?.id ?? 'nueva'}`;
  return (
    <>
      <label htmlFor={`${p}-nombre`} className={ETIQUETA}>
        Nombre
      </label>
      <input
        id={`${p}-nombre`}
        name="nombre"
        required
        maxLength={120}
        defaultValue={norma?.nombre ?? ''}
        placeholder="Ej.: OTA 2028, o Decreto que actualiza la UTM"
        className={CLASE_CAMPO}
      />
      <label htmlFor={`${p}-desde`} className={ETIQUETA}>
        Rige desde
      </label>
      <CampoFecha
        id={`${p}-desde`}
        name="vigente_desde"
        required
        defaultValue={norma?.vigente_desde ?? ''}
        className={CLASE_CAMPO}
      />
      <label htmlFor={`${p}-numero`} className={ETIQUETA}>
        Número <span className="font-normal text-suave">(se puede completar después)</span>
      </label>
      <input
        id={`${p}-numero`}
        name="numero"
        maxLength={40}
        defaultValue={norma?.numero ?? ''}
        placeholder="Ej.: Ordenanza 1234"
        className={CLASE_CAMPO}
      />
      <label htmlFor={`${p}-sancion`} className={ETIQUETA}>
        Fecha de sanción <span className="font-normal text-suave">(opcional)</span>
      </label>
      <CampoFecha
        id={`${p}-sancion`}
        name="fecha_sancion"
        defaultValue={norma?.fecha_sancion ?? ''}
        className={CLASE_CAMPO}
      />
      {norma ? (
        <label className="mt-4 flex items-start gap-2 text-sm">
          <input type="checkbox" name="confirmada" defaultChecked={norma.confirmada} className="mt-1" />
          Confirmada: los valores se controlaron contra la norma sancionada. Mientras esté marcada, no se pueden cambiar.
        </label>
      ) : (
        <>
          <label htmlFor={`${p}-copiar`} className={ETIQUETA}>
            Con qué valores empieza
          </label>
          <select id={`${p}-copiar`} name="copiar_de" defaultValue="" className={CLASE_CAMPO}>
            <option value="">Vacía: cargo solo lo que cambia</option>
            {normas.map((n) => (
              <option key={n.id} value={n.id}>
                Copiar todos los valores de {n.nombre}
              </option>
            ))}
          </select>
        </>
      )}
    </>
  );
}
