import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import { porcentaje, type FilaRetencionApi } from '@/lib/tesoreria';

import { parametro, type Parametros } from '../../expedientes/datos';
import { accesoTesoreria } from '../datos';
import { Subsecciones } from './Subsecciones';

export const metadata: Metadata = { title: 'Retenciones practicadas' };

const MESES = [
  'Enero',
  'Febrero',
  'Marzo',
  'Abril',
  'Mayo',
  'Junio',
  'Julio',
  'Agosto',
  'Septiembre',
  'Octubre',
  'Noviembre',
  'Diciembre',
];

/** Suma de importes con 2 decimales, en centavos (sin coma flotante). */
function sumar(valores: string[]): string {
  const total = valores.reduce((acc, v) => {
    const [e = '0', d = ''] = v.split('.');
    return acc + BigInt(e) * 100n + BigInt(`${d}00`.slice(0, 2));
  }, 0n);
  const cent = total % 100n;
  return `${total / 100n}.${cent.toString().padStart(2, '0')}`;
}

export default async function Retenciones({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoTesoreria();
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  if (!acceso.ve_retenciones) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Las retenciones las ven Tesorería, Contaduría, Auditoría y los administradores.
      </p>
    );
  }
  const p = await searchParams;
  const [a, m] = acceso.hoy.split('-').map(Number);
  const anioElegido = Number(parametro(p, 'anio', 4));
  const mesElegido = Number(parametro(p, 'mes', 2));
  const anio = Number.isInteger(anioElegido) && anioElegido >= 2000 ? anioElegido : (a ?? acceso.anio);
  const mes = Number.isInteger(mesElegido) && mesElegido >= 1 && mesElegido <= 12 ? mesElegido : (m ?? 1);
  let filas: FilaRetencionApi[] = [];
  let error: string | null = null;
  try {
    filas = await llamarApi<FilaRetencionApi[]>(`/api/v1/tesoreria/retenciones?anio=${anio}&mes=${mes}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar las retenciones.';
  }
  const porTipo = new Map<string, string[]>();
  for (const f of filas) porTipo.set(f.tipo_nombre, [...(porTipo.get(f.tipo_nombre) ?? []), f.importe]);
  return (
    <div className="space-y-5">
      <Subsecciones actual="practicadas" />
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4">
        <div>
          <label htmlFor="r-mes" className="block text-sm font-medium">
            Mes
          </label>
          <select
            id="r-mes"
            name="mes"
            defaultValue={mes}
            className="mt-1 rounded-md border border-borde bg-white px-3 py-2"
          >
            {MESES.map((nombre, n) => (
              <option key={nombre} value={n + 1}>
                {nombre}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="r-anio" className="block text-sm font-medium">
            Año
          </label>
          <input
            id="r-anio"
            name="anio"
            inputMode="numeric"
            pattern="\d{4}"
            defaultValue={anio}
            className="mt-1 w-28 rounded-md border border-borde bg-white px-3 py-2"
          />
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Ver
        </button>
      </form>
      <p className="text-sm text-suave">
        Las retenciones con certificado de {MESES[mes - 1]?.toLowerCase()} de {anio}, de los pagos vigentes: es lo que
        se declara y deposita en cada organismo.
      </p>
      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : filas.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          No hay retenciones practicadas en ese mes.
        </p>
      ) : (
        <>
          <dl className="grid gap-3 sm:grid-cols-3">
            {[...porTipo.entries()].map(([tipo, importes]) => (
              <div key={tipo} className="rounded-lg border border-borde bg-white p-3">
                <dt className="text-sm text-suave">{tipo}</dt>
                <dd className="text-lg font-semibold">{pesos(sumar(importes))}</dd>
                <dd className="text-xs text-suave">{importes.length} certificado(s)</dd>
              </div>
            ))}
          </dl>
          <div className="overflow-x-auto rounded-lg border border-borde bg-white">
            <table className="w-full text-sm">
              <caption className="sr-only">Retenciones practicadas del mes</caption>
              <thead className="bg-fondo text-left">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Certificado
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Fecha
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Retención
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Proveedor
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Base
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Alícuota
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Retenido
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borde">
                {filas.map((f) => (
                  <tr key={f.id}>
                    <td className="px-3 py-2">
                      <Link href={`/tesoreria/certificados/${f.id}`} className="text-marca-700 underline">
                        {f.certificado}
                      </Link>
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">{fechaCalendario(f.fecha)}</td>
                    <td className="px-3 py-2">
                      <span className="block">{f.tipo_nombre}</span>
                      <span className="block text-xs text-suave">
                        {f.concepto_nombre} · {f.condicion_nombre}
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      <span className="block">{f.proveedor_nombre}</span>
                      <span className="block text-xs text-suave">
                        CUIT {f.cuit} · Orden {f.orden} · Expte. {f.expediente}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(f.base)}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      {f.alicuota ? porcentaje(f.alicuota) : 'Escala'}
                    </td>
                    <td className="px-3 py-2 text-right font-medium whitespace-nowrap">{pesos(f.importe)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
