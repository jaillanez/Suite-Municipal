'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi, type ProveedorDetalleApi } from '@/lib/api';

export interface EstadoCambio {
  ok: boolean;
  mensaje: string;
}

export async function cambiarEstadoProveedor(
  _anterior: EstadoCambio | null,
  datos: FormData,
): Promise<EstadoCambio> {
  const id = String(datos.get('id') ?? '');
  const estado = String(datos.get('estado') ?? '');
  const motivo = String(datos.get('motivo') ?? '');
  try {
    const p = await llamarApi<ProveedorDetalleApi>(`/api/v1/proveedores/${encodeURIComponent(id)}/estado`, {
      method: 'POST',
      body: JSON.stringify({ estado, motivo }),
    });
    revalidatePath(`/registro-proveedores/${id}`);
    return { ok: true, mensaje: `Listo: el proveedor quedó «${p.estado_etiqueta}» y se le avisó por correo.` };
  } catch (error) {
    return { ok: false, mensaje: error instanceof ErrorApi ? error.message : 'No pudimos guardar el cambio.' };
  }
}
