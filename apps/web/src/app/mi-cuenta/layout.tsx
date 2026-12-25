import { LogOut } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';

import { config } from '@/lib/config';
import { haySesion } from '@/lib/portal/api';

import './portal.css';
import marca from './rivadavia-cumple.png';

export const metadata: Metadata = {
  title: { default: 'Mi cuenta · Rivadavia Conecta', template: '%s · Rivadavia Conecta' },
  description: 'Habilitación comercial y declaración jurada de los comercios de Rivadavia, San Juan.',
  robots: { index: false, follow: false },
};
export const dynamic = 'force-dynamic';

/* eslint-disable @next/next/no-html-link-for-pages -- son del sitio de Comercio, otra aplicación en la misma
   dirección: <Link> buscaría esas páginas acá. */
const SITIO = [
  { href: '/', etiqueta: 'Inicio' },
  { href: '/habilitacion', etiqueta: 'Habilitación' },
  { href: '/seguimiento', etiqueta: 'Seguimiento' },
  { href: '/verificar', etiqueta: 'Verificar' },
];

export default async function LayoutPortal({ children }: { children: React.ReactNode }) {
  if (!config.portalPrendido) notFound();
  const adentro = await haySesion();
  return (
    <div className="portal-comercio flex min-h-dvh flex-col bg-white">
      <header className="border-b border-borde bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-x-4 px-4 py-2 sm:py-3">
          <a href="/" aria-label="Rivadavia Conecta · Comercios" className="flex min-w-0 items-center gap-3">
            {/* eslint-disable-next-line @next/next/no-img-element -- la imagen ya viene a su medida */}
            <img src={marca.src} alt="" width={81} height={34} className="h-[34px] w-auto" />
            <span className="border-l border-marca-200 pl-3">
              <span className="block text-base font-extrabold leading-tight tracking-tight text-marca-900 sm:text-xl">
                Rivadavia Conecta
              </span>
              <span className="mt-0.5 block text-xs leading-tight text-suave">Comercios</span>
            </span>
          </a>
          <nav aria-label="Principal" className="flex items-center gap-x-1 text-sm">
            {SITIO.map((s) => (
              <a
                key={s.href}
                href={s.href}
                className="rounded-md px-3 py-2 text-suave hover:text-marca-700 max-md:hidden"
              >
                {s.etiqueta}
              </a>
            ))}
            <Link
              href="/mi-cuenta"
              className="whitespace-nowrap rounded-md bg-marca-50 px-3 py-2 font-medium text-marca-700"
            >
              Mi cuenta
            </Link>
            {adentro && (
              <form action="/mi-cuenta/salir" method="post">
                <button type="submit" className="inline-flex items-center gap-1.5 rounded-md px-2 py-2 text-suave">
                  <LogOut aria-hidden className="size-4" />
                  Salir
                </button>
              </form>
            )}
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-4 sm:py-6">{children}</main>
      <footer className="bg-marca-900 text-sm text-white/80">
        <div className="mx-auto max-w-6xl px-4 py-3">
          {/* En el celular el menú del sitio va acá, para no ocupar la pantalla. */}
          <nav aria-label="Sitio de Comercio" className="mb-2 flex flex-wrap gap-x-4 gap-y-1 md:hidden">
            {SITIO.map((s) => (
              <a key={s.href} href={s.href} className="py-1 text-white underline">
                {s.etiqueta}
              </a>
            ))}
          </nav>
          <p>Municipalidad de Rivadavia, San Juan</p>
        </div>
      </footer>
    </div>
  );
}
