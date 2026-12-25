import type { Metadata } from 'next';

import { Inspector } from './Inspector';

export const metadata: Metadata = { title: 'Inspecciones' };

/**
 * Pantalla del inspector para el celular. Está fuera de (privado) porque tiene que abrir sin señal:
 * no trae nada del servidor. Los datos los pide y guarda el navegador, y la API controla quién es.
 */
export default function PaginaInspector() {
  return <Inspector />;
}
