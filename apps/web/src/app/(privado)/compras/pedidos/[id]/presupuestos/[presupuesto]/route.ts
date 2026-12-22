import { archivoDeApi } from '@/lib/archivo-api';

/** El presupuesto original que mandó el proveedor. */
export async function GET(_: Request, { params }: { params: Promise<{ id: string; presupuesto: string }> }) {
  const { id, presupuesto } = await params;
  return archivoDeApi(
    `/api/v1/compras/pedidos/${encodeURIComponent(id)}/presupuestos/${encodeURIComponent(presupuesto)}/archivo`,
  );
}
