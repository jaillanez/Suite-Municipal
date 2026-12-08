import { reenviarArchivo } from '../../descarga';

export async function GET(_pedido: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return reenviarArchivo(`/api/v1/habilitaciones/inspecciones/${encodeURIComponent(id)}/acta`);
}
