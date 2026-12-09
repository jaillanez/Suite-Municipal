'use client';

import { Pencil, UserPlus } from 'lucide-react';
import { useActionState, useEffect, useRef, useState } from 'react';

import { AYUDA_ROL, NOMBRE_ROL, ROLES, type UsuarioApi } from '@/lib/usuarios';

import { guardarUsuario, type EstadoUsuario } from './acciones';

/** Botón y formulario modal para agregar (sin `usuario`) o modificar a una persona. */
export function FormularioUsuario({ usuario }: { usuario?: UsuarioApi }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, guardando] = useActionState<EstadoUsuario | null, FormData>(async (anterior, datos) => {
    const r = await guardarUsuario(anterior, datos);
    if (r.ok) setAbierto(false);
    return r;
  }, null);

  useEffect(() => {
    if (abierto) dialogo.current?.showModal();
    else dialogo.current?.close();
  }, [abierto]);

  const sufijo = usuario?.id ?? 'nuevo';
  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className={
          usuario
            ? 'inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo'
            : 'inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white'
        }
      >
        {usuario ? <Pencil aria-hidden className="size-4" /> : <UserPlus aria-hidden className="size-4" />}
        {usuario ? 'Modificar' : 'Agregar persona'}
      </button>
      {estado?.ok && (
        <p role="status" className="mt-2 text-sm text-exito">
          {estado.mensaje}
        </p>
      )}
      <dialog
        ref={dialogo}
        onClose={() => setAbierto(false)}
        aria-labelledby={`titulo-usuario-${sufijo}`}
        className="m-auto w-[min(34rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/30"
      >
        <form action={accion} className="p-5">
          <h2 id={`titulo-usuario-${sufijo}`} className="text-lg font-semibold">
            {usuario ? `Modificar a ${usuario.nombre}` : 'Agregar persona'}
          </h2>
          {usuario ? (
            <>
              <input type="hidden" name="id" value={usuario.id} />
              <p className="mt-1 text-sm text-suave">DNI {usuario.dni}</p>
            </>
          ) : (
            <>
              <p className="mt-1 text-sm text-suave">
                Va a entrar con su DNI y su contraseña de Riva+. El nombre se actualiza con el de Riva+ cuando ingrese.
              </p>
              <label htmlFor="usuario-dni" className="mt-4 block text-sm font-medium">
                DNI
              </label>
              <input
                id="usuario-dni"
                name="dni"
                inputMode="numeric"
                required
                maxLength={12}
                placeholder="Por ejemplo 20123456"
                className="mt-1 w-full rounded-md border border-borde px-3 py-2"
              />
              <label htmlFor="usuario-nombre" className="mt-4 block text-sm font-medium">
                Nombre y apellido
              </label>
              <input
                id="usuario-nombre"
                name="nombre"
                required
                minLength={3}
                maxLength={160}
                className="mt-1 w-full rounded-md border border-borde px-3 py-2"
              />
            </>
          )}
          <fieldset className="mt-4">
            <legend className="text-sm font-medium">Roles en 1908</legend>
            <div className="mt-2 space-y-2">
              {ROLES.map((rol) => (
                <label key={rol} className="flex items-start gap-2 text-sm">
                  <input
                    type="checkbox"
                    name="roles"
                    value={rol}
                    defaultChecked={usuario ? usuario.roles.includes(rol) : rol === 'usuario'}
                    className="mt-1"
                  />
                  <span>
                    <span className="font-medium">{NOMBRE_ROL[rol]}</span>
                    <span className="block text-xs text-suave">{AYUDA_ROL[rol]}</span>
                  </span>
                </label>
              ))}
            </div>
            {usuario?.administrador_fijo && (
              <p className="mt-2 text-xs text-suave">
                Esta persona es administradora fija (configurada en el servidor): lo sigue siendo aunque desmarques el rol.
              </p>
            )}
          </fieldset>
          {usuario && (
            <label className="mt-4 flex items-center gap-2 text-sm">
              <input type="checkbox" name="activo" defaultChecked={usuario.activo} />
              Puede entrar a 1908 (desmarcar para quitarle el acceso)
            </label>
          )}
          {estado && !estado.ok && (
            <p role="alert" className="mt-3 text-sm text-error">
              {estado.mensaje}
            </p>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={() => setAbierto(false)} className="rounded-md border border-borde px-4 py-2 text-sm">
              Cancelar
            </button>
            <button
              type="submit"
              disabled={guardando}
              className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {guardando ? 'Guardando…' : 'Guardar'}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
