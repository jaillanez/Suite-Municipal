import { archivoPublicoDeApi } from '@/lib/archivo-api';

export async function GET(_: Request, { params }: { params: Promise<{ codigo: string }> }) {
  return archivoPublicoDeApi(`/api/v1/publico/inspectores/${encodeURIComponent((await params).codigo)}/foto`);
}
