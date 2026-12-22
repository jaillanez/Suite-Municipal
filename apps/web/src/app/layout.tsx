import type { Metadata, Viewport } from 'next';

import './globals.css';
import { ValidacionEnCastellano } from '@/components/ValidacionEnCastellano';
import { NOMBRE_SISTEMA } from '@/lib/marca';

export const metadata: Metadata = {
  title: { default: NOMBRE_SISTEMA, template: `%s · ${NOMBRE_SISTEMA}` },
  description: 'Gestión administrativa municipal: presupuesto, contabilidad, tesorería y compras.',
};

export const viewport: Viewport = { width: 'device-width', initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es-AR">
      <body className="min-h-dvh font-sans antialiased">
        {children}
        <ValidacionEnCastellano />
      </body>
    </html>
  );
}
