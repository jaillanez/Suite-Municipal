import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import { ErrorApi, llamarApi } from '@/lib/api';
import type { FlujoConfigApi, OpcionRequisitoApi, RecorridosApi } from '@/lib/expedientes';

import { Accion } from '../../presupuesto/Accion';
import { cambiarTipoTramite, crearTipoTramite } from '../acciones';
import { accesoExpedientes } from '../datos';
import { COLORES } from './colores';
import { Lienzo } from './Lienzo';
import { EditarConservacion } from './Plazo';

export const metadata: Metadata = { title: 'Recorridos de trámites' };

/** Recorridos de cada tipo de trámite, dibujados como diagrama de flujo. Mesa de Entradas crea
 * tipos y arma o cambia sus recorridos en el lienzo; las demás oficinas los consultan. */
export default async function Flujos({ searchParams }: { searchParams: Promise<{ tipo?: string }> }) {
  const [resultado, parametros] = await Promise.all([accesoExpedientes(), searchParams]);
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;
  let datos: RecorridosApi = { puede_editar: false, flujos: [] };
  let requisitos: OpcionRequisitoApi[] = [];
  let sinTipo: number | null = null;
  let error: string | null = null;
  try {
    [datos, requisitos, { sin_tipo_anios: sinTipo }] = await Promise.all([
      llamarApi<RecorridosApi>('/api/v1/expedientes-config/recorridos'),
      llamarApi<OpcionRequisitoApi[]>('/api/v1/expedientes-config/recorridos/requisitos'),
      llamarApi<{ sin_tipo_anios: number | null }>('/api/v1/expedientes-config/conservacion'),
    ]);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar los recorridos.';
  }
  if (error) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {error}
      </p>
    );
  }
  const { flujos, puede_editar: editable } = datos;
  const elegido: FlujoConfigApi | undefined =
    flujos.find((f) => f.tipo.codigo === parametros.tipo) ?? flujos.find((f) => f.tipo.activo) ?? flujos[0];

  return (
    <div className="space-y-4">
      <p className="text-sm text-suave">
        Cada tipo de trámite tiene su recorrido. El pase sigue las flechas y no sale si falta algo de lo que pide el
        paso; en una decisión, la oficina que da el pase elige la respuesta. Para volver atrás se usa «Devolver». Los
        expedientes sin tipo siguen con el pase libre.
      </p>

      <nav aria-label="Tipos de trámite" className="flex flex-wrap items-center gap-2">
        {flujos.map((f) => {
          const activo = f.tipo.codigo === elegido?.tipo.codigo;
          return (
            <Link
              key={f.tipo.codigo}
              href={`/expedientes/flujos?tipo=${encodeURIComponent(f.tipo.codigo)}`}
              aria-current={activo ? 'page' : undefined}
              className={`rounded-full border px-4 py-1.5 text-sm ${
                activo ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
              } ${f.tipo.activo ? '' : 'text-suave line-through'}`}
            >
              {f.tipo.nombre}
            </Link>
          );
        })}
        {editable && (
          <Accion
            accion={crearTipoTramite}
            ocultos={{}}
            texto="+ Nuevo tipo de trámite"
            titulo="Nuevo tipo de trámite"
            descripcion="Arranca con un recorrido mínimo (inicio, la nota de la oficina que inicia y fin) para que lo dibujes."
            textoConfirmar="Crear y dibujar"
            variante="principal"
          >
            <label htmlFor="t-nombre" className="mt-4 block text-sm font-medium">
              Nombre
            </label>
            <input
              id="t-nombre"
              name="nombre"
              required
              minLength={3}
              maxLength={80}
              placeholder="Por ejemplo: Pago a proveedores"
              className={CLASE_CAMPO}
            />
            <label htmlFor="t-codigo" className="mt-4 block text-sm font-medium">
              Código corto <span className="font-normal text-suave">(2 a 12 letras o números)</span>
            </label>
            <input
              id="t-codigo"
              name="codigo"
              required
              pattern="[A-Za-z0-9]{2,12}"
              maxLength={12}
              placeholder="Por ejemplo: PAGO"
              className={`${CLASE_CAMPO} max-w-48 uppercase`}
            />
          </Accion>
        )}
      </nav>

      {!elegido ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          Todavía no hay tipos de trámite.
          {editable && ' Creá el primero con «+ Nuevo tipo de trámite».'}
        </p>
      ) : (
        <section aria-labelledby="t-recorrido" className="space-y-3">
          <h2
            id="t-recorrido"
            className="rounded-full px-6 py-3 text-center text-lg font-semibold text-white"
            style={{ background: `linear-gradient(90deg, ${COLORES.inicio}, #a99cf5)` }}
          >
            Recorrido: {elegido.tipo.nombre}
            <span className="ml-2 text-sm font-normal opacity-90">
              versión {elegido.version}
              {!elegido.tipo.activo && ' · dado de baja'}
            </span>
          </h2>
          <div className="flex flex-wrap items-center gap-2 text-sm text-suave">
            <span>{textoAnios(elegido.tipo.conservacion_anios ?? null)}</span>
            {acceso.gestiona && (
              <EditarConservacion
                tipo={elegido.tipo.codigo}
                nombre={elegido.tipo.nombre}
                anios={elegido.tipo.conservacion_anios ?? null}
              />
            )}
            {editable && (
              <Accion
                accion={cambiarTipoTramite}
                ocultos={{ codigo: elegido.tipo.codigo }}
                texto="Nombre o baja"
                accesible={`del tipo ${elegido.tipo.nombre}`}
                titulo={`Tipo de trámite: ${elegido.tipo.nombre}`}
                descripcion="Un tipo dado de baja ya no se ofrece en la carátula; los expedientes que ya lo tienen siguen su recorrido."
                textoConfirmar="Guardar"
              >
                <label htmlFor="tc-nombre" className="mt-4 block text-sm font-medium">
                  Nombre
                </label>
                <input
                  id="tc-nombre"
                  name="nombre"
                  required
                  minLength={3}
                  maxLength={80}
                  defaultValue={elegido.tipo.nombre}
                  className={CLASE_CAMPO}
                />
                <label htmlFor="tc-activo" className="mt-4 block text-sm font-medium">
                  Estado
                </label>
                <select
                  id="tc-activo"
                  name="activo"
                  defaultValue={elegido.tipo.activo ? 'si' : 'no'}
                  className={CLASE_CAMPO}
                >
                  <option value="si">Activo: se ofrece en la carátula</option>
                  <option value="no">Dado de baja</option>
                </select>
              </Accion>
            )}
          </div>
          <Lienzo
            key={`${elegido.tipo.codigo}-${elegido.version}`}
            codigo={elegido.tipo.codigo}
            version={elegido.version}
            dibujo={elegido.dibujo}
            oficinas={acceso.oficinas}
            requisitos={requisitos}
            editable={editable}
          />
        </section>
      )}

      <section aria-labelledby="t-sin-tipo" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-sin-tipo" className="font-semibold">
          Expedientes sin tipo
        </h2>
        <p className="mt-1 text-sm text-suave">Pase libre, sin recorrido.</p>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-suave">
          <span>{textoAnios(sinTipo)}</span>
          {acceso.gestiona && <EditarConservacion tipo="" nombre="expedientes sin tipo" anios={sinTipo} />}
        </div>
      </section>
    </div>
  );
}

function textoAnios(anios: number | null) {
  return anios === null
    ? 'Plazo de conservación: sin definir.'
    : `Se conserva ${anios} ${anios === 1 ? 'año' : 'años'} después de archivado.`;
}
