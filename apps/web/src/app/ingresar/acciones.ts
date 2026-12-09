'use server';

import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';

import { config } from '@/lib/config';
import { COOKIE_SESION, opcionesSesion } from '@/lib/cookies';
import { ingresarConDni } from '@/lib/identidad';
import { dniValido, limpiarDni, rutaInternaSegura, sellarSesion, TAMANO_MAXIMO_COOKIE } from '@/lib/sesion';

export interface EstadoIngreso {
  mensaje: string;
  dni: string;
}

/** Comprueba DNI y contraseña (los de Riva+) y abre la sesión de 1908. */
export async function ingresar(_anterior: EstadoIngreso | null, datos: FormData): Promise<EstadoIngreso> {
  const dniEscrito = String(datos.get('dni') ?? '');
  const dni = limpiarDni(dniEscrito);
  const password = String(datos.get('password') ?? '');
  if (!dniValido(dni)) {
    return { mensaje: 'Escribí tu DNI, solo números (por ejemplo 20123456).', dni: dniEscrito };
  }
  if (!password) return { mensaje: 'Escribí tu contraseña.', dni: dniEscrito };

  const resultado = await ingresarConDni(dni, password);
  if (!resultado.ok) return { mensaje: resultado.mensaje, dni: dniEscrito };

  const valor = await sellarSesion(resultado.sesion, config.sessionSecret);
  if (valor.length > TAMANO_MAXIMO_COOKIE) {
    console.error('La cookie de sesión supera el tamaño admitido', valor.length);
    return { mensaje: 'No pudimos completar el ingreso. Intentá de nuevo en unos minutos.', dni: dniEscrito };
  }
  (await cookies()).set(COOKIE_SESION, valor, opcionesSesion());
  redirect(rutaInternaSegura(datos.get('volver')));
}
