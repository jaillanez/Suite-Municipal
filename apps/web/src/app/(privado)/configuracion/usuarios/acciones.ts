'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import { dniValido, limpiarDni } from '@/lib/sesion';
import { rolesDelFormulario, type UsuarioApi } from '@/lib/usuarios';

export interface EstadoUsuario {
  ok: boolean;
  mensaje: string;
}

/** Agrega (sin `id`) a una persona por DNI, o cambia (con `id`) sus roles y si está activa. */
export async function guardarUsuario(_anterior: EstadoUsuario | null, datos: FormData): Promise<EstadoUsuario> {
  const id = String(datos.get('id') ?? '');
  const roles = rolesDelFormulario(datos.getAll('roles'));
  try {
    if (id) {
      const u = await llamarApi<UsuarioApi>(`/api/v1/usuarios/${encodeURIComponent(id)}`, {
        method: 'PUT',
        body: JSON.stringify({ roles, activo: datos.get('activo') === 'on' }),
      });
      revalidatePath('/configuracion/usuarios');
      return { ok: true, mensaje: `Se guardaron los cambios de ${u.nombre}.` };
    }
    const dni = limpiarDni(String(datos.get('dni') ?? ''));
    const nombre = String(datos.get('nombre') ?? '').trim();
    if (!dniValido(dni)) return { ok: false, mensaje: 'Escribí el DNI, solo números (por ejemplo 20123456).' };
    if (nombre.length < 3) return { ok: false, mensaje: 'Escribí el nombre y apellido.' };
    const u = await llamarApi<UsuarioApi>('/api/v1/usuarios', {
      method: 'POST',
      body: JSON.stringify({ dni, nombre, roles }),
    });
    revalidatePath('/configuracion/usuarios');
    return { ok: true, mensaje: `Se agregó a ${u.nombre}. Ya puede entrar con su DNI y su contraseña de Riva+.` };
  } catch (error) {
    return { ok: false, mensaje: error instanceof ErrorApi ? error.message : 'No pudimos guardar el usuario.' };
  }
}
