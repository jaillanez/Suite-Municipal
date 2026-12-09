import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';
import { NOMBRE_ROL, type UsuarioApi } from '@/lib/usuarios';

import { FormularioUsuario } from './FormularioUsuario';

export const metadata: Metadata = { title: 'Usuarios' };

export default async function Usuarios() {
  const resultado = await sesionActual();
  if (resultado.tipo !== 'ok') return null;
  if (!resultado.sesion.permisos.includes('configurar')) {
    return (
      <div className="mx-auto max-w-3xl">
        <h1 className="text-2xl font-semibold">Usuarios</h1>
        <p className="mt-2 text-suave">Solo los administradores pueden ver y asignar los roles de cada persona.</p>
      </div>
    );
  }

  let usuarios: UsuarioApi[] = [];
  let error: string | null = null;
  try {
    usuarios = await llamarApi<UsuarioApi[]>('/api/v1/usuarios');
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar los usuarios.';
  }

  return (
    <div className="mx-auto max-w-4xl">
      <p className="text-sm">
        <Link href="/configuracion" className="text-marca-700 underline">
          Configuración
        </Link>{' '}
        / Usuarios
      </p>
      <div className="mt-2 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Usuarios</h1>
          <p className="mt-1 max-w-2xl text-suave">
            Cada persona entra con su DNI y su contraseña de Riva+. Acá se decide qué puede hacer en 1908. Quien entra
            por primera vez aparece en la lista sin roles hasta que un administrador se los asigna.
          </p>
        </div>
        {!error && <FormularioUsuario />}
      </div>

      {error ? (
        <p role="alert" className="mt-6 text-error">
          {error}
        </p>
      ) : usuarios.length === 0 ? (
        <p className="mt-6 text-suave">Todavía no hay usuarios. Usá «Agregar persona».</p>
      ) : (
        <ul className="mt-6 divide-y divide-borde rounded-lg border border-borde bg-white">
          {usuarios.map((u) => (
            <li key={u.id} className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className={`font-medium ${u.activo ? '' : 'text-suave line-through'}`}>{u.nombre}</p>
                <p className="text-sm text-suave">
                  DNI {u.dni}
                  {u.email ? ` · ${u.email}` : ''}
                </p>
                <p className="mt-1 flex flex-wrap gap-2 text-xs">
                  {u.roles.length === 0 && !u.administrador_fijo ? (
                    <span className="rounded bg-error/10 px-2 py-0.5 text-error">Sin roles: no puede operar</span>
                  ) : (
                    [...new Set([...u.roles, ...(u.administrador_fijo ? ['administrador'] : [])])].map((r) => (
                      <span key={r} className="rounded bg-fondo px-2 py-0.5">
                        {NOMBRE_ROL[r] ?? r}
                      </span>
                    ))
                  )}
                  {!u.activo && <span className="rounded bg-fondo px-2 py-0.5">Sin acceso</span>}
                  {u.administrador_fijo && <span className="rounded bg-fondo px-2 py-0.5">Administrador fijo</span>}
                </p>
                <p className="mt-1 text-xs text-suave">
                  {u.ultimo_ingreso ? `Último ingreso: ${fechaHora(u.ultimo_ingreso)}` : 'Todavía no ingresó'} · Última
                  modificación por {u.actualizado_por}
                </p>
              </div>
              <FormularioUsuario usuario={u} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
