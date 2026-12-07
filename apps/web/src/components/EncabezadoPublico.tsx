import { LogIn } from 'lucide-react';
import Link from 'next/link';
import { NOMBRE_SISTEMA } from '@/lib/marca';

/** Encabezado de las páginas públicas (sin sesión). */
export function EncabezadoPublico({ municipio }: { municipio: { nombre: string; provincia: string } | null }) {
  return (
    <header className="border-b border-borde bg-white">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-4">
        <Link href="/" className="block">
          <span className="block text-lg font-semibold text-marca-900">{NOMBRE_SISTEMA}</span>
          {municipio && (
            <span className="block text-sm text-suave">
              Municipalidad de {municipio.nombre}
              {municipio.provincia ? `, ${municipio.provincia}` : ''}
            </span>
          )}
        </Link>
        <a
          href="/auth/login"
          className="inline-flex items-center gap-2 rounded-md border border-borde px-3 py-2 text-sm hover:bg-fondo"
        >
          <LogIn aria-hidden className="size-4" />
          Personal municipal
        </a>
      </div>
    </header>
  );
}
