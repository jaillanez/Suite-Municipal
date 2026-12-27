import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaCalendario } from '@/lib/fechas';
import { numeroParaCampo } from '@/lib/gasto';
import { type NormaValoresApi, porGrupo, type ValorApi, valorVisible } from '@/lib/rentas';

import { Accion } from '../../../presupuesto/Accion';
import { guardarValor, quitarValor } from '../../acciones';
import { accesoRentas, leer } from '../../datos';

export const metadata: Metadata = { title: 'Valores de la norma · Rentas' };

const ETIQUETA = 'mt-4 block text-sm font-medium';
const UNIDAD: Record<ValorApi['tipo'], string> = {
  utm: 'en UTM',
  porcentaje: 'en porcentaje',
  pesos: 'en pesos',
  cantidad: 'en números enteros',
};

export default async function PaginaNorma({ params }: { params: Promise<{ id: string }> }) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { id } = await params;
  const r = await leer<NormaValoresApi>(
    `/api/v1/rentas/normas/${encodeURIComponent(id)}/valores`,
    'No pudimos cargar los valores.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const { norma, grupos, valores } = r.datos;
  const edita = acceso.datos.opera && !norma.confirmada;
  const cargados = porGrupo(
    grupos,
    valores.filter((v) => v.valor !== null),
  );
  const faltan = porGrupo(
    grupos,
    valores.filter((v) => v.valor === null),
  );
  return (
    <div className="space-y-5">
      <div>
        <Link href="/rentas/valores" className="text-sm text-marca-700 underline">
          Volver a las normas
        </Link>
        <h2 className="mt-2 text-lg font-semibold">{norma.nombre}</h2>
        <p className="mt-1 text-sm text-suave">
          Rige desde el {fechaCalendario(norma.vigente_desde)}
          {norma.numero && ` · ${norma.numero}`}
          {norma.confirmada && ' · Confirmada: para cambiar un valor, primero hay que sacarle la confirmación.'}
        </p>
      </div>
      {cargados.length === 0 && (
        <p className="rounded-md border border-borde bg-white p-4 text-sm">
          Esta norma todavía no tiene valores: sigue rigiendo todo lo de la norma anterior.
        </p>
      )}
      {cargados.map((g) => (
        <section key={g.titulo} className="rounded-lg border border-borde bg-white p-4" aria-label={g.titulo}>
          <h3 className="font-semibold">{g.titulo}</h3>
          <ul className="mt-2 text-sm">
            {g.valores.map((v) => (
              <li
                key={v.codigo}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-borde py-2"
              >
                <div className="min-w-0 flex-1 basis-64">
                  <p>
                    {v.nombre}
                    {v.multiplicadores.length > 0 && (
                      <span className="text-suave">
                        {' '}
                        · por {v.multiplicadores.map((m) => m.nombre.toLowerCase()).join(' × ')}
                      </span>
                    )}
                  </p>
                  {v.nota && <p className="text-xs text-suave">{v.nota}</p>}
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  {v.articulo && <span className="text-suave">Art. {v.articulo}</span>}
                  <span className="min-w-24 text-right font-medium tabular-nums">{valorVisible(v.tipo, v.valor!)}</span>
                  {edita && (
                    <>
                      <Editar norma={norma.id} v={v} texto="Modificar" />
                      <Accion
                        accion={quitarValor}
                        ocultos={{ norma: norma.id, codigo: v.codigo }}
                        texto="Quitar"
                        titulo={`Quitar «${v.nombre}»`}
                        descripcion="Deja de estar en esta norma. Vuelve a regir el valor de la norma anterior, si lo tiene."
                        accesible={v.nombre}
                        variante="peligro"
                        textoConfirmar="Quitar"
                      />
                    </>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {edita && faltan.length > 0 && (
        <details className="rounded-lg border border-borde bg-white p-4">
          <summary className="cursor-pointer font-semibold">Cargar otro valor en esta norma</summary>
          {faltan.map((g) => (
            <div key={g.titulo} className="mt-4">
              <h3 className="text-sm font-semibold">{g.titulo}</h3>
              <ul className="mt-1 text-sm">
                {g.valores.map((v) => (
                  <li key={v.codigo} className="flex items-center justify-between gap-4 border-t border-borde py-2">
                    <span>{v.nombre}</span>
                    <Editar norma={norma.id} v={v} texto="Cargar" />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}

function Editar({ norma, v, texto }: { norma: string; v: ValorApi; texto: string }) {
  const id = `v-${v.codigo.replace(/\W/g, '-')}`;
  return (
    <Accion
      accion={guardarValor}
      ocultos={{ norma, codigo: v.codigo }}
      texto={texto}
      titulo={v.nombre}
      accesible={v.nombre}
      textoConfirmar="Guardar"
    >
      <label htmlFor={id} className={ETIQUETA}>
        Valor <span className="font-normal text-suave">({UNIDAD[v.tipo]})</span>
      </label>
      <input
        id={id}
        name="valor"
        required
        inputMode="decimal"
        defaultValue={v.valor === null ? '' : numeroParaCampo(v.valor)}
        className={CLASE_CAMPO}
      />
      <label htmlFor={`${id}-art`} className={ETIQUETA}>
        Artículo <span className="font-normal text-suave">(opcional)</span>
      </label>
      <input id={`${id}-art`} name="articulo" maxLength={20} defaultValue={v.articulo} className={CLASE_CAMPO} />
    </Accion>
  );
}
