import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/lib/clases';
import { API_COMERCIO, type InspectorApi, type RutaApi, claseRuta } from '@/lib/comercio';
import { fechaCalendario, fechaHora } from '@/lib/fechas';

import { accesoHabilitaciones, leer } from '../../../../habilitaciones/datos';
import { Accion } from '../../../../presupuesto/Accion';
import { CAJA } from '../../../../rentas/contribuyentes/Listas';
import { Problema } from '../../../../rentas/contribuyentes/Problema';
import { asignarRuta, cerrarRuta, reabrirRuta } from '../../../acciones';
import { Paradas } from './Paradas';

export const metadata: Metadata = { title: 'Ruta de inspección · Comercio' };

export default async function VerRuta({ params }: { params: Promise<{ id: string }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { opera } = acceso.datos;
  const { id } = await params;
  const [r, inspectores] = await Promise.all([
    leer<RutaApi>(`${API_COMERCIO}/rutas/${encodeURIComponent(id)}`, 'No pudimos cargar la ruta.'),
    leer<InspectorApi[]>(`${API_COMERCIO}/inspectores`, 'No pudimos cargar los inspectores.'),
  ]);
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  const { fila, resumen, paradas } = r.datos;
  const abierta = fila.estado !== 'cerrada';
  const faltan = fila.paradas - fila.marcadas;
  const disponibles = inspectores.ok ? inspectores.datos.filter((i) => i.activo && i.email) : [];
  return (
    <div className="space-y-5 text-sm">
      <Link href="/comercio/inspecciones/rutas" className="text-marca-700 underline print:hidden">
        ← Volver a las rutas
      </Link>
      <section className={CAJA}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold">{fila.nombre}</h2>
            <p className="text-suave">
              {fechaCalendario(fila.fecha)} · {fila.inspector || 'Sin inspector'}
            </p>
            <p className="mt-2">
              <span className={`inline-block rounded-full border px-3 py-0.5 font-medium ${claseRuta(fila.estado)}`}>
                {fila.estado_etiqueta}
              </span>
              <span className="ml-2">
                {fila.marcadas} de {fila.paradas} hechas
              </span>
            </p>
          </div>
          {opera && (
            <div className="flex flex-wrap gap-2 print:hidden">
              {abierta ? (
                <>
                  <Accion
                    accion={asignarRuta}
                    ocultos={{ ruta: fila.id }}
                    texto={fila.inspector_id ? 'Cambiar inspector' : 'Asignar inspector'}
                    titulo="Asignar inspector"
                    descripcion={
                      fila.marcadas > 0 ? 'La ruta ya empezó: quien la tenía deja de verla y no puede mandar lo que le falte.' : undefined
                    }
                    textoConfirmar="Asignar"
                    soloAviso={disponibles.length === 0}
                    variante={fila.inspector_id ? 'secundario' : 'principal'}
                  >
                    {disponibles.length === 0 ? (
                      <p className="mt-3">Primero agregá un inspector en la pestaña Inspectores.</p>
                    ) : (
                      <>
                        <label htmlFor="a-inspector" className="mt-4 block text-sm font-medium">
                          Inspector
                        </label>
                        <select id="a-inspector" name="inspector" required defaultValue={fila.inspector_id ?? ''} className={CLASE_CAMPO}>
                          <option value="" disabled>
                            Elegí un inspector
                          </option>
                          {disponibles.map((i) => (
                            <option key={i.id} value={i.id}>
                              {i.nombre}
                            </option>
                          ))}
                        </select>
                      </>
                    )}
                  </Accion>
                  <Accion
                    accion={cerrarRuta}
                    ocultos={{ ruta: fila.id }}
                    texto="Cerrar ruta"
                    titulo="Cerrar la ruta"
                    descripcion={
                      faltan > 0
                        ? `${faltan === 1 ? 'Queda 1 parada' : `Quedan ${faltan} paradas`} sin hacer: se van a poder sumar a otra ruta.`
                        : 'Todas las paradas están hechas.'
                    }
                  />
                </>
              ) : (
                <Accion
                  accion={reabrirRuta}
                  ocultos={{ ruta: fila.id }}
                  texto="Reabrir"
                  titulo="Reabrir la ruta"
                  descripcion="Sirve si el inspector trabajó sin señal y le quedó algo sin mandar."
                />
              )}
            </div>
          )}
        </div>
        <p className="mt-3 text-xs text-suave">
          La armó {r.datos.creada_por}, {fechaHora(r.datos.creada_en)}
          {r.datos.cerrada_en && ` · Se cerró el ${fechaHora(r.datos.cerrada_en)}`}
          {resumen?.visitas_fuera_de_ruta
            ? ` · Ese día hizo además ${resumen.visitas_fuera_de_ruta} ${resumen.visitas_fuera_de_ruta === 1 ? 'visita' : 'visitas'} fuera de la ruta`
            : ''}
        </p>
      </section>
      <Paradas key={paradas.map((p) => p.id).join()} ruta={fila.id} paradas={paradas} ordena={opera && abierta} />
    </div>
  );
}
