import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
  output: 'standalone',
  poweredByHeader: false,
  // El portal del comercio se ve bajo la dirección de otro sitio que ya usa /_next.
  assetPrefix: process.env.NODE_ENV === 'production' ? '/m1908' : undefined,
  // El formulario público de proveedores adjunta papeles (hasta 5 MB cada uno, varios por envío).
  experimental: { serverActions: { bodySizeLimit: '40mb' } },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
        ],
      },
      {
        // La liquidación (PDF) se ve dentro de la ventana de la conciliación, en un marco del
        // mismo sitio. Va después: pisa el DENY de arriba solo para esta ruta.
        source: '/tesoreria/correo/adjunto',
        headers: [{ key: 'X-Frame-Options', value: 'SAMEORIGIN' }],
      },
      {
        // Igual, los documentos de un contribuyente, un inmueble o un comercio.
        source: '/rentas/contribuyentes/documento/:id',
        headers: [{ key: 'X-Frame-Options', value: 'SAMEORIGIN' }],
      },
    ];
  },
};

export default nextConfig;
