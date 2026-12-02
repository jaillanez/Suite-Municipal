import { CheckCircle2, CircleAlert, Settings } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { llamarApi } from '@/lib/api';
import { sesionActual } from '@/lib/sesion-actual';

export const metadata: Metadata = { title: 'Inicio' };

const NOMBRE_ROL: Record<string, string> = { administrador: 'Administrador', usuario: 'Usuario' };

const PROXIMAS_ETAPAS = [
  'Registro de proveedores',
  'Presupuesto',
  'Compras y contrataciones',
  'Contabilidad',
  'Tesorería: órdenes de pago, bancos, caja y conciliaciones',
  'Flota y habilitaciones',
];

async function estadoSistema(): Promise<boolean> {
  try {
    await llamarApi('/health/db', {}, false);
    return true;
  } catch {
    return false;
  }
}

export default async function Inicio() {
  const [resultado, sistemaOk] = await Promise.all([sesionActual(), estadoSistema()]);
  if (resultado.tipo !== 'ok') return null;
  const { sesion } = resultado;
  const puedeConfigurar = sesion.permisos.includes('configurar');

  return (
    <div className="mx-auto max-w-5xl">
      <h1 className="text-2xl font-semibold">Hola, {sesion.nombre.split(' ')[0] || sesion.nombre}</h1>
      <p className="mt-1 text-suave">Este es el inicio de suite-municipal.</p>

      <div className="mt-6 grid gap-4 md:grid-cols-2">
        <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby="t-acceso">
          <h2 id="t-acceso" className="font-semibold">
            Tu acceso
          </h2>
          <dl className="mt-3 space-y-2 text-sm">
            <div>
              <dt className="text-suave">Usuario</dt>
              <dd>{sesion.email}</dd>
            </div>
            <div>
              <dt className="text-suave">Roles en suite-municipal</dt>
              <dd>{sesion.roles.map((r) => NOMBRE_ROL[r] ?? r).join(', ')}</dd>
            </div>
          </dl>
        </section>

        <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby="t-estado">
          <h2 id="t-estado" className="font-semibold">
            Estado del sistema
          </h2>
          {sistemaOk ? (
            <p className="mt-3 flex items-center gap-2 text-sm text-exito">
              <CheckCircle2 aria-hidden className="size-4" />
              El sistema y la base de datos responden con normalidad.
            </p>
          ) : (
            <p className="mt-3 flex items-center gap-2 text-sm text-error">
              <CircleAlert aria-hidden className="size-4" />
              La base de datos no responde. Avisá al área de sistemas.
            </p>
          )}
        </section>

        <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby="t-accesos">
          <h2 id="t-accesos" className="font-semibold">
            Accesos
          </h2>
          <Link
            href="/configuracion"
            className="mt-3 inline-flex items-center gap-2 rounded-md border border-borde px-3 py-2 text-sm hover:bg-fondo"
          >
            <Settings aria-hidden className="size-4" />
            {puedeConfigurar ? 'Administrar configuración' : 'Ver configuración'}
          </Link>
        </section>

        <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby="t-etapas">
          <h2 id="t-etapas" className="font-semibold">
            Módulos en preparación
          </h2>
          <p className="mt-1 text-sm text-suave">Se habilitan en este orden a medida que se terminan.</p>
          <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm">
            {PROXIMAS_ETAPAS.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  );
}
