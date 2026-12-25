'use client';

import { useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/components/Modal';
import { hoySanJuan, MESES } from '@/lib/fechas';
import {
  ANUNCIOS,
  type DatosComercioApi,
  type ListasApi,
  MODALIDADES,
  type PorUnirApi,
  REGIMENES_ESPECIALES,
  TENENCIAS,
} from '@/lib/rentas';

import { guardarComercio } from '../acciones';
import { Campo, conComa, Grupo, Marca, Observaciones, Opciones, Texto } from './Campos';
import { CamposDomicilio } from './CamposDomicilio';
import { Formulario } from './Formulario';
import { Ubicacion } from './Ubicacion';

const NO_ESTA = 'no';
const MAXIMO_ANUNCIOS = 30;

/** Los últimos 24 meses cerrados, más el que ya estaba cargado: «2026-12-01» → «Diciembre de 2026». */
function mesesParaDeclarar(cargado: string | null | undefined): Record<string, string> {
  const [anio = 0, mes = 1] = hoySanJuan().split('-').map(Number);
  const claves = Array.from({ length: 24 }, (_, n) => {
    const total = anio * 12 + mes - 2 - n;
    return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}-01`;
  });
  if (cargado && !claves.includes(cargado)) claves.push(cargado);
  return Object.fromEntries(
    claves.map((c) => {
      const nombre = MESES[Number(c.slice(5, 7)) - 1] ?? '';
      return [c, `${nombre.charAt(0).toUpperCase()}${nombre.slice(1)} de ${c.slice(0, 4)}`];
    }),
  );
}

function Fecha({
  id,
  name,
  etiqueta,
  valor,
  futura = false,
}: {
  id: string;
  name: string;
  etiqueta: string;
  valor?: string | null;
  futura?: boolean;
}) {
  return (
    <Campo id={id} etiqueta={etiqueta}>
      <CampoFecha
        id={id}
        name={name}
        defaultValue={valor ?? undefined}
        max={futura ? undefined : hoySanJuan()}
        className={CLASE_CAMPO}
      />
    </Campo>
  );
}

/**
 * Con `persona` es uno nuevo a su nombre; si no, se modifica `valor`. Si el comercio ya tiene trámite
 * en Habilitaciones se elige, y lo que dice el trámite no se vuelve a escribir.
 */
export function FormComercio({
  persona,
  valor,
  porUnir,
  listas,
}: {
  persona?: { id: string; nombre: string };
  valor?: DatosComercioApi;
  porUnir: PorUnirApi[];
  listas: ListasApi;
}) {
  const opciones: PorUnirApi[] = valor?.solicitud_id
    ? [{ id: valor.solicitud_id, nombre: valor.nombre, domicilio: valor.partes.linea }, ...porUnir]
    : porUnir;
  const [cual, setCual] = useState(valor ? (valor.solicitud_id ?? NO_ESTA) : opciones.length ? '' : NO_ESTA);
  const [modalidad, setModalidad] = useState(valor?.modalidad ?? 'local');
  const [regimen, setRegimen] = useState(valor?.regimen ?? '');
  const propio = valor?.solicitud_id ? undefined : valor;
  const ambulante = modalidad.startsWith('ambulante');
  const base = '/rentas/contribuyentes';
  return (
    <Formulario
      titulo={persona ? `Nuevo comercio de ${persona.nombre}` : `Comercio ${valor?.nombre}`}
      accion={guardarComercio}
      ocultos={
        persona ? { persona: persona.id } : { comercio: valor?.id ?? '', version: String(valor?.version ?? 0) }
      }
      volver={persona ? `${base}/personas/${persona.id}?ver=comercios` : `${base}/comercios/${valor?.id}`}
    >
      <Grupo titulo="Qué comercio es">
        {opciones.length > 0 && (
          <Campo id="k-hab" etiqueta="¿Es uno de sus comercios de Habilitaciones?" ancho>
            <select id="k-hab" value={cual} onChange={(e) => setCual(e.target.value)} required className={CLASE_CAMPO}>
              <option value="" disabled>
                Elegí
              </option>
              {opciones.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.nombre}, {o.domicilio}
                </option>
              ))}
              <option value={NO_ESTA}>No, es otro</option>
            </select>
            {cual && cual !== NO_ESTA && (
              <p className="mt-1 text-xs text-suave">El nombre, el rubro, el domicilio y la nomenclatura salen de su trámite.</p>
            )}
          </Campo>
        )}
        <input type="hidden" name="solicitud" value={cual === NO_ESTA ? '' : cual} />
        {cual === NO_ESTA && (
          <>
            <Texto id="k-nombre" name="nombre" etiqueta="Nombre del comercio" valor={propio?.nombre} maximo={200} obligatorio />
            <Texto id="k-rubro" name="rubro" etiqueta="Rubro" valor={propio?.rubro} maximo={120} lista={listas.rubros} />
          </>
        )}
        <Opciones
          id="k-modalidad"
          name="modalidad"
          etiqueta="Modalidad"
          opciones={MODALIDADES}
          valor={modalidad}
          vacio={null}
          alCambiar={setModalidad}
        />
        <Texto id="k-numero" name="numero" etiqueta="Número de comercio" valor={valor?.numero} maximo={20} />
        <Fecha id="k-inicio" name="inicio_el" etiqueta="Inicio de actividades" valor={valor?.inicio_el} />
        <Fecha id="k-inscripto" name="inscripto_el" etiqueta="Inscripción municipal" valor={valor?.inscripto_el} />
      </Grupo>

      {cual === NO_ESTA && (
        <Grupo titulo="Domicilio del comercio">
          <CamposDomicilio nombre="partes" valor={propio?.partes} listas={listas} local />
          <Texto
            id="k-nomenclatura"
            name="nomenclatura"
            etiqueta="Nomenclatura del inmueble"
            valor={propio?.nomenclatura}
            maximo={30}
            modo="numeric"
          />
        </Grupo>
      )}

      <Grupo titulo="Local">
        <Texto
          id="k-superficie"
          name="superficie"
          etiqueta="Superficie en m²"
          valor={conComa(valor?.superficie)}
          maximo={15}
          modo="decimal"
        />
        <Opciones id="k-tenencia" name="tenencia" etiqueta="Cómo ocupa el local" opciones={TENENCIAS} valor={valor?.tenencia ?? ''} />
        <Texto id="k-galeria" name="galeria" etiqueta="Galería o centro comercial" valor={valor?.galeria} maximo={200} />
        {modalidad === 'kiosco' && (
          <Fecha id="k-concesion" name="concesion_hasta" etiqueta="La concesión vence el" valor={valor?.concesion_hasta} futura />
        )}
        {ambulante && (
          <>
            <Fecha id="k-libreta" name="libreta_vence_el" etiqueta="La libreta sanitaria vence el" valor={valor?.libreta_vence_el} futura />
            <Fecha
              id="k-manipulacion"
              name="manipulacion_vence_el"
              etiqueta="Manipulación de alimentos vence el"
              valor={valor?.manipulacion_vence_el}
              futura
            />
          </>
        )}
      </Grupo>

      <Grupo titulo="Para la Tasa Comercial">
        <Opciones
          id="k-regimen"
          name="regimen"
          etiqueta="Régimen"
          opciones={REGIMENES_ESPECIALES}
          valor={regimen}
          vacio="Según su condición ante el IVA"
          alCambiar={setRegimen}
        />
        <Opciones
          id="k-zona"
          name="zona"
          etiqueta="Zona"
          opciones={{ A: 'Zona A', B: 'Zona B: el resto del departamento' }}
          valor={valor?.zona ?? ''}
          ayuda="Zona A: tramos de Libertador, José I. de la Roza, Rastreador Calívar, Hipólito Yrigoyen y Ruta del Sol (art. 19)."
        />
        {regimen === 'educativo' && (
          <Texto
            id="k-alumnos"
            name="alumnos"
            etiqueta="Alumnos matriculados"
            valor={valor?.alumnos ? String(valor.alumnos) : ''}
            maximo={6}
            entero
          />
        )}
        <Texto
          id="k-ingresos"
          name="ingresos"
          etiqueta="Ingresos del mes, en pesos"
          valor={conComa(valor?.ingresos)}
          maximo={22}
          modo="decimal"
        />
        <Opciones
          id="k-mes"
          name="ingresos_mes"
          etiqueta="Mes declarado"
          opciones={mesesParaDeclarar(valor?.ingresos_mes)}
          valor={valor?.ingresos_mes ?? ''}
        />
        <Fecha id="k-declarado" name="declarado_el" etiqueta="Fecha de la declaración jurada" valor={valor?.declarado_el} />
        <Marca name="estacional" marcada={valor?.estacional ?? false}>
          Vende por temporada
        </Marca>
      </Grupo>

      <Grupo titulo="Vereda, estacionamiento y publicidad">
        <Texto
          id="k-mesas"
          name="mesas_m2"
          etiqueta="Mesas y sillas en la vereda, en m²"
          valor={conComa(valor?.mesas_m2)}
          maximo={12}
          modo="decimal"
        />
        <Texto
          id="k-boxes"
          name="boxes"
          etiqueta="Estacionamientos reservados"
          valor={valor?.boxes ? String(valor.boxes) : ''}
          maximo={4}
          entero
        />
        <Carteles valor={valor} />
      </Grupo>

      <Grupo titulo="Contacto del comercio">
        <Texto id="k-celular" name="celular" etiqueta="Celular" valor={valor?.celular} maximo={40} tipo="tel" />
        <Texto id="k-correo" name="correo" etiqueta="Correo" valor={valor?.correo} maximo={255} tipo="email" />
      </Grupo>

      <Grupo titulo="Ubicación y otros datos">
        <Ubicacion valor={valor} />
        <Observaciones id="k-obs" valor={valor?.observaciones} />
      </Grupo>
    </Formulario>
  );
}

function Carteles({ valor }: { valor?: DatosComercioApi }) {
  const [filas, setFilas] = useState(() =>
    (valor?.anuncios ?? []).map((a, n) => ({ clave: n, tipo: a.tipo, m2: conComa(a.m2), cantidad: String(a.cantidad) })),
  );
  const agregar = () =>
    setFilas((f) => [...f, { clave: Math.max(-1, ...f.map((x) => x.clave)) + 1, tipo: '', m2: '', cantidad: '1' }]);
  return (
    <div className="space-y-3 sm:col-span-full">
      <p className="text-sm font-medium">Carteles y publicidad</p>
      {filas.map((f, n) => (
        <div key={f.clave} role="group" aria-label={`Cartel ${n + 1}`} className="grid items-end gap-3 sm:grid-cols-[1fr_7rem_7rem_auto]">
          <Opciones
            id={`k-anuncio-${f.clave}`}
            name="anuncio_tipo"
            etiqueta="Tipo"
            opciones={ANUNCIOS}
            valor={f.tipo}
            vacio="Elegí"
          />
          <Texto id={`k-anuncio-m2-${f.clave}`} name="anuncio_m2" etiqueta="m² cada uno" valor={f.m2} maximo={10} modo="decimal" />
          <Texto id={`k-anuncio-n-${f.clave}`} name="anuncio_cantidad" etiqueta="Cantidad" valor={f.cantidad} maximo={4} entero />
          <button
            type="button"
            onClick={() => setFilas((x) => x.filter((o) => o.clave !== f.clave))}
            aria-label={`Quitar el cartel ${n + 1}`}
            className={CLASE_BOTON_SECUNDARIO}
          >
            Quitar
          </button>
        </div>
      ))}
      {filas.length < MAXIMO_ANUNCIOS && (
        <button type="button" onClick={agregar} className={CLASE_BOTON_SECUNDARIO}>
          Agregar cartel
        </button>
      )}
    </div>
  );
}
