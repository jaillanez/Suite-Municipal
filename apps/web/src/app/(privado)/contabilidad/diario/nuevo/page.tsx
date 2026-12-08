import type { Metadata } from 'next';
import Link from 'next/link';

import type { CuentaDiarioApi } from '@/lib/diario';

import { Error, SinAcceso } from '../../Filtros';
import { accesoDiario, leer } from '../../datos-diario';
import { FormularioAsiento } from './FormularioAsiento';

export const metadata: Metadata = { title: 'Nuevo asiento' };

export default async function NuevoAsiento() {
  const acceso = await accesoDiario();
  if (!acceso.ok || !acceso.datos.ve) return <SinAcceso acceso={acceso} />;
  if (!acceso.datos.registra) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Los asientos los registra un integrante de Contaduría.{' '}
        <Link href="/contabilidad/diario" className="underline">
          Volver al libro diario
        </Link>
      </p>
    );
  }
  const cuentas = await leer<CuentaDiarioApi[]>('/api/v1/contabilidad/diario/cuentas', 'No pudimos cargar las cuentas.');
  return (
    <section aria-labelledby="t-nuevo" className="space-y-4">
      <div>
        <Link href="/contabilidad/diario" className="text-sm text-marca-700 underline">
          Volver al libro diario
        </Link>
        <h2 id="t-nuevo" className="mt-2 text-lg font-semibold">
          Nuevo asiento
        </h2>
        <p className="text-sm text-suave">
          Cada línea va al Debe o al Haber de una cuenta patrimonial imputable o de una partida. El Debe y el Haber
          tienen que sumar lo mismo. El número lo da el sistema al registrar.
        </p>
      </div>
      {!cuentas.ok ? (
        <Error mensaje={cuentas.mensaje} />
      ) : (
        <FormularioAsiento cuentas={cuentas.datos} hoy={acceso.datos.hoy} />
      )}
    </section>
  );
}
