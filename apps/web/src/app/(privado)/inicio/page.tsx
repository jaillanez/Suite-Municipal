import { BookOpen, CheckCircle2, CircleAlert, FolderOpen, Settings, Store } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { llamarApi, type ListadoProveedoresApi } from '@/lib/api';
import type { ResumenBandejaApi } from '@/lib/expedientes';
import { sesionActual } from '@/lib/sesion-actual';
import { NOMBRE_SISTEMA } from '@/lib/marca';

export const metadata: Metadata = { title: 'Inicio' };

const NOMBRE_ROL: Record<string, string> = {
  administrador: 'Administrador',
  usuario: 'Usuario',
  registro_proveedores: 'Registro de proveedores',
  contabilidad: 'Contabilidad',
  presupuesto: 'Presupuesto (Hacienda)',
  expedientes: 'Expedientes (Mesa de Entradas)',
};

// Orden acordado con el municipio el 02/12/2026: el circuito de compra va antes de tesorería.
const PROXIMAS_ETAPAS = [
  'Compras: recepción, facturas y compromiso',
  'Tesorería: órdenes de pago, bancos, caja y conciliaciones',
  'Contabilidad: asientos, libro diario y mayor',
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

async function resumenExpedientes(): Promise<ResumenBandejaApi | null> {
  try {
    return await llamarApi<ResumenBandejaApi>('/api/v1/expedientes/bandeja/resumen');
  } catch {
    return null;
  }
}

async function totalesProveedores(): Promise<ListadoProveedoresApi['totales'] | null> {
  try {
    return (await llamarApi<ListadoProveedoresApi>('/api/v1/proveedores?estado=presentada')).totales;
  } catch {
    return null;
  }
}

export default async function Inicio() {
  const [resultado, sistemaOk, expedientes] = await Promise.all([
    sesionActual(),
    estadoSistema(),
    resumenExpedientes(),
  ]);
  if (resultado.tipo !== 'ok') return null;
  const { sesion } = resultado;
  // La empresa de afuera que inspecciona las antenas entra solo ahí.
  if (!sesion.permisos.includes('ingresar')) redirect('/antenas');
  const puedeConfigurar = sesion.permisos.includes('configurar');
  const revisaProveedores = sesion.permisos.includes('revisar_proveedores');
  const totales = revisaProveedores ? await totalesProveedores() : null;

  return (
    <div className="mx-auto max-w-5xl">
      <h1 className="text-2xl font-semibold">Hola, {sesion.nombre.split(' ')[0] || sesion.nombre}</h1>
      <p className="mt-1 text-suave">Este es el inicio de {NOMBRE_SISTEMA}.</p>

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
              <dt className="text-suave">Roles en el sistema</dt>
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
            className="mt-3 flex w-fit items-center gap-2 rounded-md border border-borde px-3 py-2 text-sm hover:bg-fondo"
          >
            <Settings aria-hidden className="size-4" />
            {puedeConfigurar ? 'Administrar configuración' : 'Ver configuración'}
          </Link>
          <Link
            href="/contabilidad"
            className="mt-2 flex w-fit items-center gap-2 rounded-md border border-borde px-3 py-2 text-sm hover:bg-fondo"
          >
            <BookOpen aria-hidden className="size-4" />
            {sesion.permisos.includes('administrar_contabilidad')
              ? 'Administrar plan de cuentas y clasificadores'
              : 'Consultar plan de cuentas y clasificadores'}
          </Link>
        </section>

        {expedientes?.participa && (
          <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby="t-expedientes">
            <h2 id="t-expedientes" className="font-semibold">
              Expedientes
            </h2>
            <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
              <div className="rounded-md bg-fondo p-2">
                <dt className="text-xs text-suave">Para recibir</dt>
                <dd className="text-xl font-semibold">{expedientes.para_recibir}</dd>
              </div>
              <div className="rounded-md bg-fondo p-2">
                <dt className="text-xs text-suave">En mi oficina</dt>
                <dd className="text-xl font-semibold">{expedientes.en_mi_oficina}</dd>
              </div>
              <div className={`rounded-md p-2 ${expedientes.vencidos > 0 ? 'bg-red-50 text-error' : 'bg-fondo'}`}>
                <dt className="text-xs">Con plazo vencido</dt>
                <dd className="text-xl font-semibold">{expedientes.vencidos}</dd>
              </div>
            </dl>
            <Link
              href="/expedientes"
              className="mt-3 inline-flex items-center gap-2 rounded-md border border-borde px-3 py-2 text-sm hover:bg-fondo"
            >
              <FolderOpen aria-hidden className="size-4" />
              Ir a mi bandeja
            </Link>
          </section>
        )}

        {revisaProveedores && (
          <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby="t-proveedores">
            <h2 id="t-proveedores" className="font-semibold">
              Registro de proveedores
            </h2>
            {totales ? (
              <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
                <div className="rounded-md bg-fondo p-2">
                  <dt className="text-xs text-suave">Para revisar</dt>
                  <dd className="text-xl font-semibold">{totales.presentada}</dd>
                </div>
                <div className="rounded-md bg-fondo p-2">
                  <dt className="text-xs text-suave">Observadas</dt>
                  <dd className="text-xl font-semibold">{totales.observada}</dd>
                </div>
                <div className="rounded-md bg-fondo p-2">
                  <dt className="text-xs text-suave">Inscriptos</dt>
                  <dd className="text-xl font-semibold">{totales.inscripto}</dd>
                </div>
              </dl>
            ) : (
              <p className="mt-3 text-sm text-error">No pudimos cargar los totales.</p>
            )}
            <Link
              href="/registro-proveedores"
              className="mt-3 inline-flex items-center gap-2 rounded-md border border-borde px-3 py-2 text-sm hover:bg-fondo"
            >
              <Store aria-hidden className="size-4" />
              Ir a la bandeja de revisión
            </Link>
          </section>
        )}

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
