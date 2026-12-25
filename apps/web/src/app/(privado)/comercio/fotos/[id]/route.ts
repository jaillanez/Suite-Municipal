import { archivoDeApi } from '@/lib/archivo-api';

/** Una foto del padrón. */
export async function GET(_pedido: Request, { params }: { params: Promise<{ id: string }> }) {
  return archivoDeApi(`/api/v1/habilitaciones/fotos/${encodeURIComponent((await params).id)}`);
}
