import { archivoDeApi } from '@/lib/archivo-api';

export async function GET(_pedido: Request, { params }: { params: Promise<{ id: string }> }) {
  return archivoDeApi(`/api/v1/declaraciones/${encodeURIComponent((await params).id)}/comprobante`);
}
