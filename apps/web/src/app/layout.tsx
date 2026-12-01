import type { Metadata, Viewport } from 'next';

import './globals.css';

export const metadata: Metadata = {
  title: { default: 'suite-municipal', template: '%s · suite-municipal' },
  description: 'Gestión administrativa municipal: presupuesto, contabilidad, tesorería y compras.',
};

export const viewport: Viewport = { width: 'device-width', initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es-AR">
      <body className="min-h-dvh font-sans antialiased">{children}</body>
    </html>
  );
}
