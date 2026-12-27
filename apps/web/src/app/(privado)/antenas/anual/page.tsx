import type { Metadata } from 'next';
import Link from 'next/link';

import { PorPaginas } from '@/components/PorPaginas';
import type { AnualApi } from '@/lib/antenas';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../../presupuesto/Accion';
import { liquidarTodas } from '../acciones';
import { ANTENAS, leer } from '../datos';
import { ErrorDeCarga, Vacio } from '../Partes';

export const metadata: Metadata = { title: 'Inspección anual · Antenas' };

/** Carga de una vez lo que paga cada antena por la inspección del año. */
export default async function Anual() {
  const r = await leer<AnualApi>(`${ANTENAS}/anual`, 'No pudimos calcular la inspección anual.');
  if (!r.ok) return <ErrorDeCarga mensaje={r.mensaje} />;
  const d = r.datos;
  const listas = d.renglones.filter((x) => x.importe !== null).length;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold">Inspección anual {d.anio}</h2>
          <p className="text-sm text-suave">
            Vence el {fechaCalendario(d.vence_el)}. {d.ya_liquidadas} ya cargadas, {listas} para cargar por {pesos(d.total)}
            {d.renglones.length > listas && ` y ${d.renglones.length - listas} con datos por completar`}.
          </p>
        </div>
        {listas > 0 && (
          <Accion
            accion={liquidarTodas}
            ocultos={{}}
            texto={listas === 1 ? 'Cargar 1 antena' : `Cargar ${listas} antenas`}
            titulo={`Inspección anual ${d.anio}`}
            descripcion={`Se carga lo que paga cada antena, ${pesos(d.total)} en total. Después se emite la boleta de cada contribuyente.`}
            textoConfirmar="Cargar"
            variante="principal"
          />
        )}
      </div>
      {d.renglones.length === 0 ? (
        <Vacio>No queda ninguna antena para cargar este año.</Vacio>
      ) : (
        <div className="overflow-x-auto rounded-md border border-borde bg-white">
          <PorPaginas
            className="w-full text-sm"
            encabezado={
              <thead className="bg-fondo text-left text-suave">
                <tr>
                  <th className="px-3 py-2 font-medium">Antena</th>
                  <th className="px-3 py-2 font-medium max-sm:hidden">Contribuyente</th>
                  <th className="px-3 py-2 text-right font-medium">Importe</th>
                </tr>
              </thead>
            }
            renglones={d.renglones.map((x) => (
              <tr key={x.antena} className="border-t border-borde align-top">
                <td className="px-3 py-2">
                  <Link href={`/antenas/${x.id}`} className="text-marca-700 underline">
                    N.º {x.antena}
                  </Link>
                  <p className="text-xs text-suave">{x.domicilio}</p>
                </td>
                <td className="px-3 py-2 max-sm:hidden">{x.titular}</td>
                <td className="px-3 py-2 text-right tabular-nums">
                  {x.importe ? pesos(x.importe) : <span className="text-xs text-amber-900">{x.problema}</span>}
                </td>
              </tr>
            ))}
          />
        </div>
      )}
    </div>
  );
}
