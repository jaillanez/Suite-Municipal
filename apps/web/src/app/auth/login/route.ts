import { NextResponse, type NextRequest } from 'next/server';

import { config } from '@/lib/config';
import { rutaInternaSegura } from '@/lib/sesion';

/** Dirección vieja del ingreso: lleva a la pantalla de ingreso conservando el regreso. */
export function GET(request: NextRequest) {
  const url = new URL(`${config.appUrl}/ingresar`);
  const volver = request.nextUrl.searchParams.get('volver');
  if (volver) url.searchParams.set('volver', rutaInternaSegura(volver));
  return NextResponse.redirect(url);
}
