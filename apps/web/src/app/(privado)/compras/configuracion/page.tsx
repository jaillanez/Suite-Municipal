import type { Metadata } from 'next';

import { llamarApi } from '@/lib/api';
import { DATOS_PEDIDO, type TipoCargadoApi } from '@/lib/compras';
import { nombreOficina } from '@/lib/expedientes';
import { hoySanJuan } from '@/lib/fechas';

import { accesoCompras, oficinas } from '../datos';
import { EditarConfiguracion } from './Formulario';
import { TiposDeContratacion } from './Tipos';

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
  const [todas, tipos] = await Promise.all([
    oficinas(),
    llamarApi<TipoCargadoApi[]>('/api/v1/compras/tipos').catch(() => null),
  ]);
  return (
    <div className="space-y-5">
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
        <div>
          <dt className="text-suave">Mandar pedidos de precios por correo</dt>
          <dd>{acceso.invitar_por_correo ? 'Sí' : 'No'}</dd>
        </div>
        <div>
          <dt className="text-suave">Aviso de pedidos repetidos</dt>
          <dd>
            {acceso.dias_repetidos === null
              ? 'Apagado'
              : `Misma oficina y mismo rubro o artículo en ${acceso.dias_repetidos} días`}
          </dd>
        </div>
        <div>
          <dt className="text-suave">Aviso de precio alto</dt>
          <dd>
            {acceso.aviso_suba_pct === null
              ? 'Apagado'
              : `Más de ${acceso.aviso_suba_pct} % sobre el último pagado`}
          </dd>
        </div>
        <div>
          <dt className="text-suave">Datos obligatorios para confirmar un pedido</dt>
          <dd>
            {DATOS_PEDIDO.filter((d) => acceso.datos_obligatorios.includes(d.valor))
              .map((d) => d.etiqueta)
              .join(', ') || 'Ninguno'}
          </dd>
        </div>
      </dl>
      <p className="mt-3 text-xs text-suave">
        A partir de cuántos días una compra figura como demorada se fija en Configuración, junto con el asistente de
        expedientes.
      </p>
      <p className="mt-2 text-xs text-suave">
        Arrancan como en el expediente 8192-D-2026: Dirección de Compras y hasta 6 presupuestos.
      </p>
    </section>
    <TiposDeContratacion tipos={tipos} hoy={hoySanJuan()} />
    </div>
  );
}
