import { archivoDeApi } from '@/lib/archivo-api';

/** Un archivo del pliego. */
export async function GET(_: Request, { params }: { params: Promise<{ id: string; pliego: string }> }) {
  const { id, pliego } = await params;
  return archivoDeApi(
    `/api/v1/compras/pedidos/${encodeURIComponent(id)}/contratacion/pliegos/${encodeURIComponent(pliego)}`,
  );
}
