import type { Metadata } from 'next';
import Link from 'next/link';

import type { CuentaBancoApi } from '@/lib/bancos';
import { claseSentido, nombrePeriodo } from '@/lib/bancos';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { AbrirLibro, Transferencia } from '../FormulariosFondos';
import { accesoBancos, accesoCaja, leer } from '../datos';

export const metadata: Metadata = { title: 'Bancos' };

export default async function Bancos() {
  const acceso = await accesoBancos();
  if (!acceso.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {acceso.mensaje}
      </p>
    );
  }
  if (!acceso.datos.ve) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Bancos lo consultan Tesorería, Contaduría y Auditoría.
      </p>
    );
  }
  const { opera, administra } = acceso.datos;
  const [cuentas, caja] = await Promise.all([
    leer<CuentaBancoApi[]>('/api/v1/bancos/cuentas', 'No pudimos cargar las cuentas.'),
    accesoCaja(),
  ]);
  const hoy = caja.ok ? caja.datos.hoy : new Date().toISOString().slice(0, 10);
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-cuentas" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="t-cuentas" className="font-semibold">
            Cuentas del municipio
          </h2>
          {opera && cuentas.ok && <Transferencia cuentas={cuentas.datos} hoy={hoy} />}
        </div>
        <p className="mt-1 text-sm text-suave">
          El libro banco de cada cuenta. Los pagos a proveedores y los depósitos de la caja entran solos; el resto
          (transferencias recibidas, comisiones, impuestos, intereses) lo carga Tesorería. Las cuentas se agregan en{' '}
          <Link href="/tesoreria/configuracion" className="underline">
            Configuración
          </Link>
          .
        </p>
        {!cuentas.ok ? (
          <p role="alert" className="mt-3 text-sm text-error">
            {cuentas.mensaje}
          </p>
        ) : cuentas.datos.length === 0 ? (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            Todavía no hay cuentas cargadas (por ejemplo, las del Banco San Juan y el BBVA).
          </p>
        ) : (
          <ul className="mt-3 grid gap-3 md:grid-cols-2">
            {cuentas.datos.map((c) => (
              <li key={c.id} className={`rounded-md border border-borde p-3 ${c.activa ? '' : 'opacity-70'}`}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-medium">
                      {c.banco} n.º {c.numero}
                      {!c.activa && <span className="ml-2 text-xs font-normal text-suave">(dada de baja)</span>}
                    </p>
                    {c.denominacion && <p className="text-xs text-suave">{c.denominacion}</p>}
                  </div>
                  {c.saldo !== null && (
                    <p className="text-right">
                      <span className="block text-xs text-suave">Saldo del libro hoy</span>
                      <span className={`text-lg font-semibold ${claseSentido(c.saldo)}`}>{pesos(c.saldo)}</span>
                    </p>
                  )}
                </div>
                {c.libro_abierto ? (
                  <ul className="mt-2 space-y-0.5 text-xs text-suave">
                    <li>
                      Libro desde el {fechaCalendario(c.fecha_inicio)} con {pesos(c.saldo_inicial)}.
                    </li>
                    <li>
                      {c.conciliada_hasta
                        ? `Conciliada hasta el ${fechaCalendario(c.conciliada_hasta)}.`
                        : 'Todavía sin conciliar.'}
                      {c.conciliaciones_abiertas.length > 0 &&
                        ` En curso: ${c.conciliaciones_abiertas.map((x) => nombrePeriodo(x.desde, x.hasta)).join(', ')}.`}
                    </li>
                    {c.cheques_sin_debitar > 0 && (
                      <li>
                        Cheques sin debitar: {c.cheques_sin_debitar} por {pesos(c.importe_cheques_sin_debitar)}.
                      </li>
                    )}
                  </ul>
                ) : (
                  <p className="mt-2 text-xs text-amber-900">
                    Falta abrir el libro con el saldo inicial: sin eso no se cargan movimientos ni se concilia.
                  </p>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  {c.libro_abierto && (
                    <Link
                      href={`/tesoreria/bancos/${c.id}`}
                      className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white"
                    >
                      Ver libro banco
                    </Link>
                  )}
                  {c.conciliaciones_abiertas.map((x) => (
                    <Link
                      key={x.id}
                      href={`/tesoreria/conciliaciones/${x.id}`}
                      className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm"
                    >
                      Seguir conciliando {nombrePeriodo(x.desde, x.hasta)}
                    </Link>
                  ))}
                  {administra && !c.conciliada_hasta && c.conciliaciones_abiertas.length === 0 && (
                    <AbrirLibro cuenta={c} hoy={hoy} />
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
