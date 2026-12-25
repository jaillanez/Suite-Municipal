import { archivoDelPortal } from '@/lib/portal/api';

export async function GET(_pedido: Request, { params }: { params: Promise<{ id: string }> }) {
  return archivoDelPortal(`/declaraciones/${encodeURIComponent((await params).id)}/comprobante`);
}
