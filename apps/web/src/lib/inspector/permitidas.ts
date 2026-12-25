/** Los pedidos que la pantalla del inspector puede pasar a la API. Cualquier otro no existe. */

const ID = '[0-9a-f-]{36}';
const PERMITIDAS: Record<string, RegExp[]> = {
  GET: [/^(yo|paquete|paquete\/version|ruta|credencial)$/],
  POST: [/^(ruta\/iniciar|visitas)$/],
  PUT: [
    new RegExp(`^paradas/${ID}$`),
    /^visitas\/[A-Za-z0-9._-]{8,80}\/fotos\/(fachada|boleta|firma)$/,
    /^credencial\/foto$/,
  ],
};

export function permitida(metodo: string, ruta: string): boolean {
  return PERMITIDAS[metodo]?.some((r) => r.test(ruta)) ?? false;
}
