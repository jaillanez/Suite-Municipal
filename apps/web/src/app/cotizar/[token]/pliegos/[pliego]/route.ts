import { archivoPublicoDeApi } from '@/lib/archivo-api';

/** Un archivo del pliego, para quien tiene el enlace personal del pedido. */
export async function GET(_: Request, { params }: { params: Promise<{ token: string; pliego: string }> }) {
  const { token, pliego } = await params;
  return archivoPublicoDeApi(
    `/api/v1/publico/cotizaciones/${encodeURIComponent(token)}/pliegos/${encodeURIComponent(pliego)}`,
  );
}
