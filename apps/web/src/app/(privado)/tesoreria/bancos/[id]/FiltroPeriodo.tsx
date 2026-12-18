'use client';

import { useState } from 'react';

import type { FiltroLibro } from '@/lib/bancos';
import { mesCompleto, rangoDelMes } from '@/lib/bancos';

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

const CAMPO = 'mt-1 rounded-md border border-borde bg-white px-3 py-2';

/**
 * Filtro del libro banco: elegir un mes completa solo «Desde» y «Hasta» con el primer y el
 * último día de ese mes (las fechas se pueden seguir cambiando a mano), y filtros de búsqueda
 * sobre los movimientos del período.
 */
export function FiltroPeriodo({
  desde,
  hasta,
  hoy,
  filtro,
  tipos,
}: {
  desde: string;
  hasta: string;
  hoy: string;
  filtro: FiltroLibro;
  tipos: string[];
}) {
  const [d, setD] = useState(desde);
  const [h, setH] = useState(hasta);
  const [anio, setAnio] = useState(Number((desde || hoy).slice(0, 4)));
  const mes = mesCompleto(d, h);
  const mesElegido = mes && Number(mes.slice(0, 4)) === anio ? String(Number(mes.slice(5, 7))) : '';

  const anioHoy = Number(hoy.slice(0, 4));
  const anios = new Set<number>();
  for (let a = anioHoy; a >= anioHoy - 6; a--) anios.add(a);
  anios.add(anio);

  function elegirMes(valor: string, a = anio) {
    if (!valor) return;
    const r = rangoDelMes(a, Number(valor));
    setD(r.desde);
    setH(r.hasta);
  }

  return (
    <form className="space-y-3 rounded-lg border border-borde bg-white p-4 print:hidden">
      <fieldset className="flex flex-wrap items-end gap-3">
        <legend className="sr-only">Período</legend>
        <div>
          <label htmlFor="lb-mes" className="block text-sm font-medium">
            Mes
          </label>
          <select id="lb-mes" value={mesElegido} onChange={(e) => elegirMes(e.target.value)} className={CAMPO}>
            <option value="">Elegir mes…</option>
            {MESES.map((nombre, n) => (
              <option key={nombre} value={n + 1}>
                {nombre}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="lb-anio" className="block text-sm font-medium">
            Año
          </label>
          <select
            id="lb-anio"
            value={anio}
            onChange={(e) => {
              const a = Number(e.target.value);
              setAnio(a);
              if (mes) elegirMes(String(Number(mes.slice(5, 7))), a);
            }}
            className={CAMPO}
          >
            {[...anios]
              .sort((x, y) => y - x)
              .map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
          </select>
        </div>
        <div>
          <label htmlFor="lb-desde" className="block text-sm font-medium">
            Desde
          </label>
          <input
            id="lb-desde"
            name="desde"
            type="date"
            value={d}
            onChange={(e) => setD(e.target.value)}
            className={CAMPO}
          />
        </div>
        <div>
          <label htmlFor="lb-hasta" className="block text-sm font-medium">
            Hasta
          </label>
          <input
            id="lb-hasta"
            name="hasta"
            type="date"
            value={h}
            onChange={(e) => setH(e.target.value)}
            className={CAMPO}
          />
        </div>
      </fieldset>
      <fieldset className="flex flex-wrap items-end gap-3">
        <legend className="sr-only">Buscar movimientos</legend>
        <div className="min-w-56 flex-1">
          <label htmlFor="lb-texto" className="block text-sm font-medium">
            Buscar en concepto o comprobante
          </label>
          <input
            id="lb-texto"
            name="texto"
            type="search"
            defaultValue={filtro.texto}
            placeholder="Ej.: PAGO FACIL o 10000864653"
            className={`${CAMPO} w-full`}
          />
        </div>
        <div>
          <label htmlFor="lb-importe" className="block text-sm font-medium">
            Importe exacto
          </label>
          <input
            id="lb-importe"
            name="importe"
            inputMode="decimal"
            defaultValue={filtro.importe}
            placeholder="Ej.: 543.149,50"
            className={`${CAMPO} w-40`}
          />
        </div>
        <div>
          <label htmlFor="lb-tipo" className="block text-sm font-medium">
            Tipo
          </label>
          <select id="lb-tipo" name="tipo" defaultValue={filtro.tipo} className={CAMPO}>
            <option value="">Todos</option>
            {tipos.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="lb-estado" className="block text-sm font-medium">
            Conciliación
          </label>
          <select id="lb-estado" name="estado" defaultValue={filtro.estado} className={CAMPO}>
            <option value="">Todos</option>
            <option value="sin_conciliar">Sin conciliar</option>
            <option value="conciliado">Conciliados</option>
            <option value="anulado">Anulados</option>
          </select>
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Ver
        </button>
      </fieldset>
    </form>
  );
}
