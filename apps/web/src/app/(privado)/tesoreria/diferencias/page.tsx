import type { Metadata } from 'next';

import { CampoFecha } from '@/components/CampoFecha';
import type { DiferenciasApi } from '@/lib/bancos';

import { parametro, type Parametros } from '../../expedientes/datos';
import { Imprimir } from '../Imprimir';
import { accesoBancos, leer } from '../datos';
import { ListaDiferencias } from './Lista';

export const metadata: Metadata = { title: 'Diferencias para revisar' };

const CAMPO = 'mt-1 w-full rounded-md border border-borde bg-white px-2 py-1.5';

export default async function Diferencias({ searchParams }: { searchParams: Promise<Parametros> }) {
  const q = await searchParams;
  const acceso = await accesoBancos();
  if (!acceso.ok || !acceso.datos.ve) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        {acceso.ok ? 'Las diferencias las consultan Tesorería, Contaduría y Auditoría.' : acceso.mensaje}
      </p>
    );
  }
  const filtro = {
    cuenta: parametro(q, 'cuenta'),
    canal: parametro(q, 'canal'),
    clase: parametro(q, 'clase'),
    desde: parametro(q, 'desde'),
    hasta: parametro(q, 'hasta'),
  };
  const busqueda = new URLSearchParams(Object.entries(filtro).filter(([, v]) => v)).toString();
  const r = await leer<DiferenciasApi>(
    `/api/v1/bancos/diferencias${busqueda ? `?${busqueda}` : ''}`,
    'No pudimos cargar las diferencias.',
  );
  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-borde bg-white p-4 print:border-0 print:p-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold">Diferencias para revisar</h2>
          <div className="flex flex-wrap items-center gap-2 print:hidden">
            <a
              href={`/tesoreria/diferencias/csv${busqueda ? `?${busqueda}` : ''}`}
              className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm"
            >
              Descargar para Excel
            </a>
            <Imprimir />
          </div>
        </div>
        <p className="mt-1 text-sm text-suave">
          Lo que quedó sin coincidir al conciliar los cobros de cada empresa (libro − banco), con los movimientos de donde
          sale. Marcá una o varias para conciliarlas o pasarlas al libro.
        </p>
        {r.ok && (
          <form method="get" className="mt-3 grid items-end gap-3 text-sm sm:grid-cols-2 lg:grid-cols-6 print:hidden">
            <label className="font-medium lg:col-span-2">
              Cuenta
              <select name="cuenta" defaultValue={filtro.cuenta} className={CAMPO}>
                <option value="">Todas</option>
                {r.datos.cuentas.map((c) => (
                  <option key={c.valor} value={c.valor}>
                    {c.etiqueta}
                  </option>
                ))}
              </select>
            </label>
            <label className="font-medium">
              Empresa
              <select name="canal" defaultValue={filtro.canal} className={CAMPO}>
                <option value="">Todas</option>
                {r.datos.canales.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label className="font-medium">
              Destino
              <select name="clase" defaultValue={filtro.clase} className={CAMPO}>
                <option value="">Todos</option>
                {r.datos.clases.map((c) => (
                  <option key={c.valor} value={c.valor}>
                    {c.etiqueta}
                  </option>
                ))}
              </select>
            </label>
            <div>
              <label htmlFor="df-desde" className="font-medium">
                Fecha desde
              </label>
              <CampoFecha id="df-desde" name="desde" defaultValue={filtro.desde} className={CAMPO} />
            </div>
            <div>
              <label htmlFor="df-hasta" className="font-medium">
                Fecha hasta
              </label>
              <CampoFecha id="df-hasta" name="hasta" defaultValue={filtro.hasta} className={CAMPO} />
            </div>
            <button type="submit" className="justify-self-start rounded-md bg-marca-600 px-3 py-1.5 font-medium text-white">
              Filtrar
            </button>
          </form>
        )}
      </section>
      {r.ok ? (
        <ListaDiferencias datos={r.datos} />
      ) : (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {r.mensaje}
        </p>
      )}
    </div>
  );
}
