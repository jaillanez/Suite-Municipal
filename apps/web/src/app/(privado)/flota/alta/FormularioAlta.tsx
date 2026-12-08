'use client';

import Link from 'next/link';
import { startTransition, useActionState, useRef } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/components/Modal';
import type { OpcionesFlotaApi } from '@/lib/flota';
import { ETIQUETA_CRITICIDAD } from '@/lib/flota';
import type { EstadoAccion } from '@/lib/presupuesto';

import { darDeAlta } from '../acciones';

const ETIQUETA = 'block text-sm font-medium';
const OPCIONAL = <span className="font-normal text-suave">(opcional)</span>;

function nuevaClave(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function FormularioAlta({ opciones }: { opciones: OpcionesFlotaApi }) {
  // La clave identifica esta alta: si se manda dos veces (doble clic, reintento) no se duplica.
  // Se crea al primer envío y se renueva solo cuando el alta salió bien.
  const clave = useRef('');
  const formulario = useRef<HTMLFormElement>(null);
  const [estado, enviar, enviando] = useActionState<(EstadoAccion & { datos?: { unidad: { id: string } } }) | null, FormData>(
    async (anterior, datos) => {
      const r = await darDeAlta(anterior, datos);
      if (r.ok) {
        formulario.current?.reset();
        clave.current = '';
      }
      return r;
    },
    null,
  );

  return (
    // Se envía a mano (no con `action`) para que, si hay un error, no se borre lo que se escribió.
    <form
      ref={formulario}
      onSubmit={(e) => {
        e.preventDefault();
        const datos = new FormData(e.currentTarget);
        if (!clave.current) clave.current = nuevaClave();
        datos.set('clave', clave.current);
        startTransition(() => enviar(datos));
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }}
      className="space-y-5"
    >
      {estado && (
        <p
          role={estado.ok ? 'status' : 'alert'}
          className={`rounded-md border p-3 text-sm ${estado.ok ? 'border-exito/30 bg-green-50 text-exito' : 'border-error/30 bg-red-50 text-error'}`}
        >
          {estado.mensaje}{' '}
          {estado.ok && estado.datos && (
            <Link href={`/flota/${estado.datos.unidad.id}`} className="underline">
              Ver la ficha
            </Link>
          )}
        </p>
      )}

      <fieldset className="rounded-lg border border-borde bg-white p-4">
        <legend className="px-1 font-semibold">Identificación</legend>
        <p className="text-sm text-suave">
          Si la patente ya está en el padrón, se completa esa unidad: nunca se duplica. Una máquina sin patente se
          identifica por el número de chasis o de motor.
        </p>
        <div className="mt-3 grid gap-4 sm:grid-cols-3">
          <div>
            <label htmlFor="a-dominio" className={ETIQUETA}>
              Patente
            </label>
            <input id="a-dominio" name="dominio" placeholder="Ej.: AB 123 CD" autoComplete="off" className={`${CLASE_CAMPO} uppercase`} />
          </div>
          <div>
            <label htmlFor="a-chasis" className={ETIQUETA}>
              N.º de chasis {OPCIONAL}
            </label>
            <input id="a-chasis" name="nro_chasis" maxLength={120} className={CLASE_CAMPO} />
          </div>
          <div>
            <label htmlFor="a-motor" className={ETIQUETA}>
              N.º de motor {OPCIONAL}
            </label>
            <input id="a-motor" name="nro_motor" maxLength={120} className={CLASE_CAMPO} />
          </div>
          <div>
            <label htmlFor="a-tipo" className={ETIQUETA}>
              Tipo
            </label>
            <select id="a-tipo" name="tipo" required className={CLASE_CAMPO} defaultValue="">
              <option value="" disabled>
                Elegí el tipo
              </option>
              {opciones.tipos.map((t) => (
                <option key={t.codigo} value={t.codigo}>
                  {t.nombre}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="a-sede" className={ETIQUETA}>
              Sede {OPCIONAL}
            </label>
            <select id="a-sede" name="sede" className={CLASE_CAMPO} defaultValue="">
              <option value="">Sin sede</option>
              {opciones.sedes.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="a-area" className={ETIQUETA}>
              Área asignada {OPCIONAL}
            </label>
            <select id="a-area" name="area_asignada" className={CLASE_CAMPO} defaultValue="">
              <option value="">Sin área</option>
              {opciones.areas.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </div>
        </div>
        {(opciones.sedes.length === 0 || opciones.areas.length === 0) && (
          <p className="mt-2 text-xs text-suave">Las sedes y las áreas se cargan en Flota → Configuración.</p>
        )}
      </fieldset>

      <fieldset className="rounded-lg border border-borde bg-white p-4">
        <legend className="px-1 font-semibold">Datos del vehículo {OPCIONAL}</legend>
        <p className="text-sm text-suave">Copialos de la cédula. Se pueden completar después desde la ficha.</p>
        <div className="mt-3 grid gap-4 sm:grid-cols-3">
          {[
            ['marca', 'Marca'],
            ['modelo', 'Modelo'],
            ['color', 'Color'],
            ['titular', 'Titular'],
          ].map(([n, e]) => (
            <div key={n}>
              <label htmlFor={`a-${n}`} className={ETIQUETA}>
                {e}
              </label>
              <input id={`a-${n}`} name={n} maxLength={120} className={CLASE_CAMPO} />
            </div>
          ))}
          <div>
            <label htmlFor="a-anio" className={ETIQUETA}>
              Año
            </label>
            <input id="a-anio" name="anio" type="number" min={1900} max={2100} className={CLASE_CAMPO} />
          </div>
          <div>
            <label htmlFor="a-crit" className={ETIQUETA}>
              Criticidad
            </label>
            <select id="a-crit" name="criticidad" className={CLASE_CAMPO} defaultValue="MEDIA">
              {Object.entries(ETIQUETA_CRITICIDAD).map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
            <p className="mt-1 text-xs text-suave">Una ambulancia es «Alta»: sus pedidos de mantenimiento arrancan con prioridad alta.</p>
          </div>
          <div>
            <label htmlFor="a-lectura" className={ETIQUETA}>
              Kilómetros (u horas) del tablero
            </label>
            <input id="a-lectura" name="lectura" inputMode="numeric" pattern="[0-9.]*" placeholder="Ej.: 120500" className={CLASE_CAMPO} />
          </div>
        </div>
      </fieldset>

      <fieldset className="rounded-lg border border-borde bg-white p-4">
        <legend className="px-1 font-semibold">Fotos {OPCIONAL}</legend>
        <p className="text-sm text-suave">
          JPG, PNG o WebP de hasta 10 MB. Desde el celular se pueden sacar en el momento. Quedan en el legajo de la
          unidad; los datos no se leen solos de la foto: cargalos arriba.
        </p>
        <div className="mt-3 grid gap-4 sm:grid-cols-2">
          {[
            ['PATENTE', 'Foto de la patente'],
            ['CEDULA', 'Foto de la cédula verde o azul'],
            ['TABLERO', 'Foto del tablero (kilómetros u horas)'],
            ['GENERAL', 'Foto general de la unidad'],
          ].map(([t, e]) => (
            <div key={t}>
              <label htmlFor={`a-foto-${t}`} className={ETIQUETA}>
                {e}
              </label>
              <input
                id={`a-foto-${t}`}
                name={`foto_${t}`}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                capture="environment"
                className="mt-1 block w-full text-sm"
              />
            </div>
          ))}
        </div>
      </fieldset>

      <div className="flex justify-end">
        <button type="submit" disabled={enviando} className={CLASE_BOTON_PRINCIPAL}>
          {enviando ? 'Guardando…' : 'Dar de alta'}
        </button>
      </div>
    </form>
  );
}
