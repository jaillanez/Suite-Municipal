import { archivoDeApi } from '@/lib/archivo-api';

/** La fachada, la boleta o la firma de una visita. */
export async function GET(_pedido: Request, { params }: { params: Promise<{ id: string; tipo: string }> }) {
  const { id, tipo } = await params;
  return archivoDeApi(`/api/v1/habilitaciones/visitas/${encodeURIComponent(id)}/fotos/${encodeURIComponent(tipo)}`);
}
