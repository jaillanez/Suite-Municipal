import { Building2, ClipboardList, Landmark, LogIn, Store, Wallet } from 'lucide-react';

import { mensajeAviso } from '@/lib/avisos';
import { datosMunicipio } from '@/lib/municipio';
import { NOMBRE_SISTEMA } from '@/lib/marca';

export const dynamic = 'force-dynamic';

const AREAS = [
  { icono: Landmark, titulo: 'Presupuesto y contabilidad', texto: 'Formulación, ejecución y registro contable.' },
  { icono: Wallet, titulo: 'Tesorería', texto: 'Órdenes de pago, bancos, caja y conciliaciones.' },
  { icono: ClipboardList, titulo: 'Compras y proveedores', texto: 'Contrataciones y registro de proveedores.' },
  { icono: Building2, titulo: 'Gestión municipal', texto: 'Habilitaciones comerciales y flota.' },
];

export default async function PaginaPublica({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [municipio, parametros] = await Promise.all([datosMunicipio(), searchParams]);
  const aviso = mensajeAviso(parametros.aviso);

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b border-borde bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-4">
          <div>
            <p className="text-lg font-semibold text-marca-900">{NOMBRE_SISTEMA}</p>
            {municipio && (
              <p className="text-sm text-suave">
                Municipalidad de {municipio.nombre}
                {municipio.provincia ? `, ${municipio.provincia}` : ''}
              </p>
            )}
          </div>
          <a
            href="/auth/login"
            className="inline-flex items-center gap-2 rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white hover:bg-marca-700"
          >
            <LogIn aria-hidden className="size-4" />
            Ingresar
          </a>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-10">
        {aviso && (
          <p role="alert" className="mb-6 rounded-md border border-marca-100 bg-marca-50 px-4 py-3 text-sm">
            {aviso}
          </p>
        )}
        <h1 className="text-3xl font-semibold text-marca-900 sm:text-4xl">
          Gestión administrativa del municipio
        </h1>
        <p className="mt-4 max-w-2xl text-suave">
          Sistema interno para el personal municipal. El acceso es con el usuario institucional, el mismo
          para todos los sistemas del municipio.
        </p>
        <a
          href="/auth/login"
          className="mt-6 inline-flex items-center gap-2 rounded-md bg-marca-600 px-5 py-3 font-medium text-white hover:bg-marca-700"
        >
          <LogIn aria-hidden className="size-5" />
          Ingresar con mi usuario
        </a>

        <section
          aria-labelledby="t-proveedores"
          className="mt-10 rounded-lg border border-marca-100 bg-marca-50 p-5"
        >
          <h2 id="t-proveedores" className="text-lg font-semibold text-marca-900">
            ¿Querés venderle al municipio?
          </h2>
          <p className="mt-1 text-sm">
            Inscribite en el registro de proveedores. Es un formulario en línea, sin crear cuenta: seguís el trámite
            con un enlace que te llega por correo.
          </p>
          <a
            href="/proveedores"
            className="mt-3 inline-flex items-center gap-2 rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white hover:bg-marca-700"
          >
            <ClipboardList aria-hidden className="size-4" />
            Inscribirme como proveedor
          </a>
        </section>

        <section
          aria-labelledby="t-habilitacion"
          className="mt-4 rounded-lg border border-marca-100 bg-marca-50 p-5"
        >
          <h2 id="t-habilitacion" className="text-lg font-semibold text-marca-900">
            ¿Vas a abrir un comercio?
          </h2>
          <p className="mt-1 text-sm">
            Pedí la habilitación comercial en línea, sin crear cuenta. Si ya tenés una, podés verificarla con el código
            del certificado.
          </p>
          <div className="mt-3 flex flex-wrap gap-3">
            <a
              href="/habilitacion"
              className="inline-flex items-center gap-2 rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white hover:bg-marca-700"
            >
              <Store aria-hidden className="size-4" />
              Pedir la habilitación
            </a>
            <a
              href="/verificar-habilitacion"
              className="inline-flex items-center gap-2 rounded-md border border-marca-600 bg-white px-4 py-2 text-sm font-medium text-marca-700"
            >
              Verificar una habilitación
            </a>
          </div>
        </section>

        <section aria-labelledby="areas" className="mt-12">
          <h2 id="areas" className="text-lg font-semibold">
            Áreas que va a cubrir el sistema
          </h2>
          <p className="mt-1 text-sm text-suave">
            Se incorporan por etapas. Por ahora el sistema tiene el ingreso, la configuración general y el registro de proveedores.
          </p>
          <ul className="mt-4 grid gap-4 sm:grid-cols-2">
            {AREAS.map(({ icono: Icono, titulo, texto }) => (
              <li key={titulo} className="rounded-lg border border-borde bg-white p-4">
                <Icono aria-hidden className="size-5 text-marca-600" />
                <p className="mt-2 font-medium">{titulo}</p>
                <p className="text-sm text-suave">{texto}</p>
              </li>
            ))}
          </ul>
        </section>
      </main>

      <footer className="border-t border-borde bg-white py-4 text-center text-xs text-suave">
        ¿Olvidaste tu contraseña? Elegí <span className="font-medium">Ingresar</span> y luego
        «¿Olvidó su contraseña?» para recibir un enlace por correo.
      </footer>
    </div>
  );
}
