import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/lib/clases';
import { API_COMERCIO, type CalleFichaApi } from '@/lib/comercio';
import { fechaHora } from '@/lib/fechas';

import { accesoHabilitaciones, leer } from '../../../habilitaciones/datos';
import { Accion } from '../../../presupuesto/Accion';
import { CAJA, Vacio } from '../../../rentas/contribuyentes/Listas';
import { Problema } from '../../../rentas/contribuyentes/Problema';
import { agregarVariante, confirmarVariante, guardarCalle } from '../../acciones';
import { CamposCalle } from '../CamposCalle';

export const metadata: Metadata = { title: 'Calle · Comercio' };

export default async function FichaCalle({ params }: { params: Promise<{ id: string }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { opera } = acceso.datos;
  const { id } = await params;
  const r = await leer<CalleFichaApi>(`${API_COMERCIO}/callejero/${encodeURIComponent(id)}`, 'No pudimos cargar la calle.');
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  const { calle, variantes } = r.datos;
  return (
    <div className="space-y-5 text-sm">
      <Link href="/comercio/callejero" className="text-marca-700 underline">
        ← Volver al callejero
      </Link>
      <section className={`${CAJA} flex flex-wrap items-start justify-between gap-3`}>
        <div>
          <h2 className="text-xl font-semibold">{calle.etiqueta}</h2>
          <p className="text-suave">
            {[
              calle.numero_min !== null && calle.numero_max !== null && `Del ${calle.numero_min} al ${calle.numero_max}`,
              !calle.activa && 'Inactiva: no aparece en los formularios',
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>
        </div>
        {opera && (
          <Accion
            accion={guardarCalle}
            ocultos={{ calle: calle.id }}
            texto="Modificar"
            titulo="Modificar la calle"
            variante="principal"
            textoConfirmar="Guardar"
          >
            <CamposCalle calle={calle} />
          </Accion>
        )}
      </section>
      <section aria-labelledby="t-variantes" className={CAJA}>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 id="t-variantes" className="font-semibold">
            Otras formas de escribirla
          </h3>
          {opera && (
            <Accion
              accion={agregarVariante}
              ocultos={{ calle: calle.id }}
              texto="Agregar"
              titulo="Agregar otra forma de escribirla"
              accesible="otra forma de escribirla"
              textoConfirmar="Agregar"
            >
              <label htmlFor="v-texto" className="mt-4 block text-sm font-medium">
                Cómo la escriben
              </label>
              <input id="v-texto" name="texto" required maxLength={200} autoComplete="off" className={CLASE_CAMPO} />
            </Accion>
          )}
        </div>
        {variantes.length === 0 ? (
          <Vacio>No hay ninguna.</Vacio>
        ) : (
          <ul className="divide-y divide-borde">
            {variantes.map((v) => (
              <li key={v.id} className="flex flex-wrap items-center justify-between gap-3 py-2">
                <div>
                  <p>{v.texto}</p>
                  <p className="text-xs text-suave">
                    {v.confirmada_por && v.confirmada_en
                      ? `Confirmó ${v.confirmada_por}, ${fechaHora(v.confirmada_en)}`
                      : ['Falta confirmar', v.justificacion].filter(Boolean).join(': ')}
                  </p>
                </div>
                {opera && !v.confirmada_por && (
                  <Accion
                    accion={confirmarVariante}
                    ocultos={{ variante: v.id }}
                    texto="Confirmar"
                    titulo="Confirmar el nombre"
                    descripcion={`«${v.texto}» se va a tomar siempre como ${calle.etiqueta}.`}
                    accesible={v.texto}
                  />
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
