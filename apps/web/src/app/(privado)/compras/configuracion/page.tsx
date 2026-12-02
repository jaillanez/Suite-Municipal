import type { Metadata } from 'next';

import { nombreOficina } from '@/lib/expedientes';

import { accesoCompras, oficinas } from '../datos';
import { EditarConfiguracion } from './Formulario';

export const metadata: Metadata = { title: 'Configuración de compras' };

export default async function Configuracion() {
  const resultado = await accesoCompras();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;
  if (!acceso.configura) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Solo un administrador cambia la configuración de compras.
      </p>
    );
  }
  const todas = await oficinas();
  return (
    <section aria-labelledby="t-config" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="t-config" className="font-semibold">
          Configuración
        </h2>
        <EditarConfiguracion acceso={acceso} oficinas={todas} />
      </div>
      <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-suave">Oficina de Compras</dt>
          <dd>{nombreOficina(todas, acceso.oficina_compras)}</dd>
        </div>
        <div>
          <dt className="text-suave">Presupuestos por cuadro comparativo</dt>
          <dd>{acceso.max_presupuestos}</dd>
        </div>
      </dl>
      <p className="mt-3 text-xs text-suave">
        Arrancan como en el expediente 8192-D-2026: Dirección de Compras y hasta 6 presupuestos. Pendiente: los topes de la
        compra directa y la cantidad mínima de presupuestos, cuando el municipio pase la norma 3322/2022.
      </p>
    </section>
  );
}
