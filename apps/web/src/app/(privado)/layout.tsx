import { BotonSalir } from '@/components/BotonSalir';
import { MenuEscritorio, MenuMovil } from '@/components/MenuPrincipal';
import { menuPara } from '@/lib/menu';
import { datosMunicipio } from '@/lib/municipio';
import { sesionActual } from '@/lib/sesion-actual';
import { NOMBRE_SISTEMA } from '@/lib/marca';

export const dynamic = 'force-dynamic';

export default async function LayoutPrivado({ children }: { children: React.ReactNode }) {
  const [resultado, municipio] = await Promise.all([sesionActual(), datosMunicipio()]);

  if (resultado.tipo !== 'ok') {
    return (
      <main className="mx-auto max-w-lg px-4 py-16">
        <h1 className="text-xl font-semibold">
          {resultado.tipo === 'sin-acceso' ? 'Sin acceso' : 'No pudimos cargar el sistema'}
        </h1>
        <p role="alert" className="mt-3 text-suave">
          {resultado.mensaje}
        </p>
        <div className="mt-6 flex gap-3">
          {resultado.tipo === 'error' && (
            <a href="/inicio" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
              Reintentar
            </a>
          )}
          <BotonSalir />
        </div>
      </main>
    );
  }

  const { sesion } = resultado;
  const menu = menuPara(sesion.permisos);
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b border-borde bg-white print:hidden">
        <div className="flex items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <MenuMovil items={menu} />
            <div>
              <p className="font-semibold text-marca-900">{NOMBRE_SISTEMA}</p>
              {municipio && <p className="text-xs text-suave">Municipalidad de {municipio.nombre}</p>}
            </div>
          </div>
          <div className="flex items-center gap-3">
            <p className="hidden text-right text-sm sm:block">
              <span className="block font-medium">{sesion.nombre}</span>
              <span className="block text-xs text-suave">{sesion.email}</span>
            </p>
            <BotonSalir />
          </div>
        </div>
      </header>
      <div className="flex flex-1">
        <MenuEscritorio items={menu} />
        <main className="min-w-0 flex-1 p-4 sm:p-6 print:p-0">{children}</main>
      </div>
    </div>
  );
}
