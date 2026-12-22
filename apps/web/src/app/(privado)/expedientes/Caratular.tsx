'use client';

import { useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { Dictado } from '@/components/Dictado';
import { CLASE_CAMPO } from '@/components/Modal';
import type { OficinaApi, TipoTramiteApi } from '@/lib/expedientes';

import { Accion } from '../presupuesto/Accion';
import { caratular } from './acciones';

/**
 * Mesa de Entradas registra la carátula. El número lo da el sistema (correlativo por año, desde 1
 * cada 1 de enero) y la letra es la de la oficina iniciadora, si ya tiene una cargada. Un
 * expediente que ya viene del sistema anterior se registra con su número y su letra.
 */
export function Caratular({
  oficinas,
  hoy,
  proximo,
  tipos = [],
}: {
  oficinas: OficinaApi[];
  hoy: string;
  proximo: number | null;
  /** Tipos de trámite activos: el elegido define el recorrido de oficinas del expediente. */
  tipos?: TipoTramiteApi[];
}) {
  const [anterior, setAnterior] = useState(false);
  const [iniciadora, setIniciadora] = useState('');
  const anio = hoy.slice(0, 4);
  const activas = oficinas.filter((o) => o.activa);
  const letraOficina = activas.find((o) => o.codigo === iniciadora)?.letra ?? null;
  return (
    <Accion
      accion={caratular}
      ocultos={{ anterior: anterior ? 'si' : 'no' }}
      texto="Registrar carátula"
      titulo="Registrar carátula de expediente"
      descripcion="El sistema le da el número al registrar: es correlativo en el año y empieza en 1 cada 1 de enero."
      textoConfirmar="Registrar"
      variante="principal"
    >
      <div className="mt-4 flex items-start gap-2">
        <input
          id="c-anterior"
          type="checkbox"
          checked={anterior}
          onChange={(e) => setAnterior(e.target.checked)}
          className="mt-1"
        />
        <label htmlFor="c-anterior" className="text-sm">
          Es un expediente anterior que ya tiene número
          <span className="block text-xs text-suave">
            Marcalo solo para cargar un expediente que viene en trámite del sistema anterior, con su número y sus fojas.
          </span>
        </label>
      </div>

      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Número</legend>
        {anterior ? (
          <div className="mt-1 grid grid-cols-3 gap-2">
            <div>
              <label htmlFor="c-numero" className="block text-xs text-suave">
                Número
              </label>
              <input
                id="c-numero"
                name="numero"
                inputMode="numeric"
                pattern="\d{1,7}"
                required
                className={CLASE_CAMPO}
              />
            </div>
            <CampoLetra />
            <div>
              <label htmlFor="c-anio" className="block text-xs text-suave">
                Año
              </label>
              <input
                id="c-anio"
                name="anio"
                inputMode="numeric"
                pattern="\d{4}"
                required
                defaultValue={anio}
                className={CLASE_CAMPO}
              />
            </div>
          </div>
        ) : (
          <div className="mt-1 grid grid-cols-3 gap-2">
            <div className="col-span-2">
              <p className="block text-xs text-suave">Número</p>
              <p id="c-numero-auto" className="mt-1 rounded-md border border-borde bg-fondo px-3 py-2 text-sm">
                {proximo !== null ? `Automático (próximo: n.º ${proximo}/${anio})` : `Automático (${anio})`}
              </p>
            </div>
            {letraOficina ? (
              <div>
                <p className="block text-xs text-suave">Letra</p>
                <p id="c-letra-auto" className="mt-1 rounded-md border border-borde bg-fondo px-3 py-2 text-sm">
                  {letraOficina}
                </p>
              </div>
            ) : (
              <CampoLetra />
            )}
          </div>
        )}
        {!anterior && (
          <p className="mt-1 text-xs text-suave">
            {iniciadora === ''
              ? 'La letra sale de la oficina iniciadora que elijas abajo. '
              : letraOficina
                ? 'La letra es la de la oficina iniciadora. '
                : 'Esta oficina todavía no tiene letra cargada: escribila (Mesa de Entradas la puede cargar en «Oficinas e integrantes»). '}
            Si otra persona registra un expediente al mismo tiempo, puede tocarte el número siguiente. El número final
            se muestra al registrar.
          </p>
        )}
      </fieldset>

      {anterior && (
        <>
          <label htmlFor="c-fecha" className="mt-4 block text-sm font-medium">
            Fecha de la carátula
          </label>
          <CampoFecha
            id="c-fecha"
            name="fecha_caratula"
            required
            max={hoy}
            defaultValue={hoy}
            className={CLASE_CAMPO}
          />
        </>
      )}
      <label htmlFor="c-iniciador" className="mt-4 block text-sm font-medium">
        Oficina iniciadora
      </label>
      <select
        id="c-iniciador"
        name="oficina_iniciadora"
        required
        value={iniciadora}
        onChange={(e) => setIniciadora(e.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí una oficina
        </option>
        {activas.map((o) => (
          <option key={o.codigo} value={o.codigo}>
            {o.nombre}
          </option>
        ))}
      </select>
      <p className="mt-1 text-xs text-suave">El expediente queda en esta oficina para que agregue el pedido.</p>
      {tipos.length > 0 && (
        <>
          <label htmlFor="c-tipo" className="mt-4 block text-sm font-medium">
            Tipo de trámite
          </label>
          <select id="c-tipo" name="tipo" defaultValue="" className={CLASE_CAMPO}>
            <option value="">Sin tipo (el pase es libre)</option>
            {tipos.map((t) => (
              <option key={t.codigo} value={t.codigo}>
                {t.nombre}
              </option>
            ))}
          </select>
          <p className="mt-1 text-xs text-suave">
            Con tipo, el expediente sigue el recorrido de oficinas de ese trámite y el pase no sale si falta algo.
          </p>
        </>
      )}
      <label htmlFor="c-asunto" className="mt-4 block text-sm font-medium">
        Asunto
      </label>
      <textarea id="c-asunto" name="asunto" required minLength={5} maxLength={500} rows={3} className={CLASE_CAMPO} />
      <Dictado campo="c-asunto" etiqueta="el asunto" />
      {anterior && (
        <>
          <label htmlFor="c-fojas" className="mt-4 block text-sm font-medium">
            Fojas que ya tiene en papel
          </label>
          <input
            id="c-fojas"
            name="fojas_iniciales"
            inputMode="numeric"
            pattern="\d{1,3}"
            required
            defaultValue="0"
            aria-describedby="c-fojas-ayuda"
            className={`${CLASE_CAMPO} max-w-32`}
          />
          <p id="c-fojas-ayuda" className="mt-1 text-xs text-suave">
            La próxima actuación sigue desde ese folio.
          </p>
        </>
      )}
    </Accion>
  );
}

function CampoLetra() {
  return (
    <div>
      <label htmlFor="c-letra" className="block text-xs text-suave">
        Letra
      </label>
      <input
        id="c-letra"
        name="letra"
        required
        maxLength={6}
        pattern="[A-Za-zÑñ]{1,6}"
        className={`${CLASE_CAMPO} uppercase`}
      />
    </div>
  );
}
