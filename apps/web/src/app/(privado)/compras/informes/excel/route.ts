import { archivoDeApi } from '@/lib/archivo-api';
import { consultaInforme, FILTROS_INFORME, type FiltrosInforme } from '@/lib/compras';

/** El informe de gasto en Excel, con los filtros de la pantalla. */
export async function GET(pedido: Request) {
  const entrada = new URL(pedido.url).searchParams;
  const filtros: FiltrosInforme = {};
  for (const f of FILTROS_INFORME) filtros[f] = (entrada.get(f) ?? '').slice(0, 40);
  return archivoDeApi(`/api/v1/compras/informes/gasto/excel${consultaInforme(filtros)}`);
}
