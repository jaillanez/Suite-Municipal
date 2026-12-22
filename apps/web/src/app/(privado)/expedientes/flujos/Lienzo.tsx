'use client';

import '@xyflow/react/dist/style.css';

import {
  Background,
  ConnectionMode,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Connection,
  type Edge,
  type EdgeChangeset,
  type Node,
  type NodeChangeset,
  type NodeProps,
} from '@xyflow/react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/components/Modal';
import type { ClaseCaja, CondicionApi, DibujoApi, OficinaApi, OpcionRequisitoApi } from '@/lib/expedientes';

import { useAviso } from '../../presupuesto/Avisos';
import { guardarRecorrido } from '../acciones';
import { acomodarEnFilas, CELDA, ladosFlecha, TAMANO } from './acomodar';
import { COLORES } from './colores';

type Estado = 'actual' | 'hecho' | 'pendiente';

type DatosCaja = {
  clase: ClaseCaja;
  oficina: string | null;
  tarea: string;
  condiciones: CondicionApi[];
  plazo_dias: number | null;
  /** Textos de los requisitos tal como vinieron de la API (solo para mostrar). */
  requisitos: string[];
  nombreOficina: string;
  editable: boolean;
  estado?: Estado;
};
type Caja = Node<DatosCaja>;
type Flecha = Edge<{ etiqueta: string }>;

const LADOS = [
  { id: 'l', pos: Position.Left },
  { id: 'r', pos: Position.Right },
  { id: 't', pos: Position.Top },
  { id: 'b', pos: Position.Bottom },
] as const;

/** Puntos para unir cajas. Todos sirven de salida y de llegada (modo «suelto»). */
function Puntos({ visibles }: { visibles: boolean }) {
  return (
    <>
      {LADOS.map((l) => (
        <Handle
          key={l.id}
          id={l.id}
          type="source"
          position={l.pos}
          isConnectable={visibles}
          style={{
            width: visibles ? 10 : 1,
            height: visibles ? 10 : 1,
            background: visibles ? COLORES.flecha : 'transparent',
            border: visibles ? '2px solid white' : 'none',
          }}
        />
      ))}
    </>
  );
}

function anillo(estado: Estado | undefined, seleccionada: boolean) {
  if (estado === 'actual') return `0 0 0 4px ${COLORES.actual}`;
  if (seleccionada) return '0 0 0 3px #1f5f99';
  return 'none';
}

function CajaOvalo({ data, selected }: NodeProps<Caja>) {
  const inicio = data.clase === 'inicio';
  return (
    <div
      className="flex items-center justify-center rounded-full text-base font-semibold"
      style={{
        width: TAMANO.inicio.w,
        height: TAMANO.inicio.h,
        background: inicio ? COLORES.inicio : COLORES.fin,
        color: inicio ? 'white' : '#123b1c',
        boxShadow: anillo(undefined, selected),
      }}
    >
      {data.tarea || (inicio ? 'Inicio' : 'Fin')}
      <Puntos visibles={data.editable} />
    </div>
  );
}

function CajaPaso({ data, selected }: NodeProps<Caja>) {
  const pendiente = data.estado === 'pendiente';
  return (
    <div
      className="flex flex-col items-center justify-center rounded-sm px-2 py-1.5 text-center"
      style={{
        width: TAMANO.paso.w,
        minHeight: TAMANO.paso.h,
        background: COLORES.paso,
        border: `2px solid ${COLORES.pasoBorde}`,
        boxShadow: anillo(data.estado, selected),
        opacity: pendiente ? 0.7 : 1,
      }}
    >
      <span className="text-[15px] font-bold leading-tight text-tinta">{data.nombreOficina}</span>
      <span className="mt-1 line-clamp-3 text-[13px] leading-snug text-tinta">{data.tarea}</span>
      {(data.plazo_dias !== null ||
        data.condiciones.length > 0 ||
        data.estado === 'hecho' ||
        data.estado === 'actual') && (
        <span className="mt-1 text-xs text-suave">
          {[
            data.estado === 'hecho' ? '✓ hecho' : '',
            data.estado === 'actual' ? 'está acá' : '',
            data.condiciones.length > 0
              ? `${data.condiciones.length} ${data.condiciones.length === 1 ? 'requisito' : 'requisitos'}`
              : '',
            data.plazo_dias !== null ? `${data.plazo_dias} d. háb.` : '',
          ]
            .filter(Boolean)
            .join(' · ')}
        </span>
      )}
      <Puntos visibles={data.editable} />
    </div>
  );
}

function CajaDecision({ data, selected }: NodeProps<Caja>) {
  const { w, h } = TAMANO.decision;
  return (
    <div className="relative flex items-center justify-center" style={{ width: w, height: h }}>
      <svg width={w} height={h} className="absolute inset-0" aria-hidden="true">
        <polygon
          points={`${w / 2},2 ${w - 2},${h / 2} ${w / 2},${h - 2} 2,${h / 2}`}
          fill={COLORES.decision}
          stroke={selected ? '#1f5f99' : COLORES.decision}
          strokeWidth={selected ? 4 : 2}
        />
      </svg>
      <span className="relative line-clamp-3 px-10 text-center text-sm font-semibold leading-tight text-white">
        {data.tarea || 'Pregunta'}
      </span>
      <Puntos visibles={data.editable} />
    </div>
  );
}

/** Textos de los botones del lienzo y de los lectores de pantalla (la biblioteca los trae en inglés). */
const TEXTOS_LIENZO = {
  'node.a11yDescription.default':
    'Tocá Enter o espacio para elegir una caja. Después podés moverla con las flechas, quitarla con Suprimir o cancelar con Escape.',
  'node.a11yDescription.keyboardDisabled':
    'Tocá Enter o espacio para elegir una caja. Se quita con Suprimir y se cancela con Escape.',
  'node.a11yDescription.ariaLiveMessage': ({ x, y }: { x: number; y: number }) =>
    `Se movió la caja. Nueva posición: x ${x}, y ${y}.`,
  'edge.a11yDescription.default':
    'Tocá Enter o espacio para elegir una flecha. Se quita con Suprimir y se cancela con Escape.',
  'controls.ariaLabel': 'Controles del lienzo',
  'controls.zoomIn.ariaLabel': 'Acercar',
  'controls.zoomOut.ariaLabel': 'Alejar',
  'controls.fitView.ariaLabel': 'Ver todo el recorrido',
  'controls.interactive.ariaLabel': 'Permitir o bloquear cambios',
  'minimap.ariaLabel': 'Mapa del recorrido',
  'handle.ariaLabel': 'Punto para unir',
};

const TIPOS_CAJA = { inicio: CajaOvalo, fin: CajaOvalo, paso: CajaPaso, decision: CajaDecision };

function centro(n: Caja) {
  const t = TAMANO[n.data.clase];
  return { x: n.position.x + (n.measured?.width ?? t.w) / 2, y: n.position.y + (n.measured?.height ?? t.h) / 2 };
}

const NOMBRE_CLASE: Record<ClaseCaja, string> = {
  inicio: 'Inicio',
  paso: 'Paso',
  decision: 'Decisión',
  fin: 'Fin',
};

export interface PropsLienzo {
  codigo: string;
  version: number;
  dibujo: DibujoApi;
  oficinas: OficinaApi[];
  requisitos: OpcionRequisitoApi[];
  editable: boolean;
  /** Para un expediente: estado de cada paso (el actual se resalta). */
  estados?: Record<number, Estado>;
  /** Alto del lienzo. */
  alto?: string;
}

/** Recorrido dibujado. Mesa de Entradas lo edita (cajas, flechas, requisitos y plazos); las
 * demás oficinas lo ven. */
export function Lienzo(props: PropsLienzo) {
  return (
    <ReactFlowProvider>
      <LienzoInterno {...props} />
    </ReactFlowProvider>
  );
}

function aCajas(
  dibujo: DibujoApi,
  nombre: (c: string | null) => string,
  editable: boolean,
  estados?: Record<number, Estado>,
): Caja[] {
  return dibujo.nodos.map((n, i) => ({
    id: String(n.orden),
    type: n.clase,
    position: { x: n.x ?? i * 240, y: n.y ?? 0 },
    deletable: editable,
    data: {
      clase: n.clase,
      oficina: n.oficina,
      tarea: n.tarea,
      condiciones: n.condiciones,
      plazo_dias: n.plazo_dias,
      requisitos: n.requisitos,
      nombreOficina: nombre(n.oficina),
      editable,
      estado: estados?.[n.orden],
    },
  }));
}

function aFlechas(dibujo: DibujoApi): Flecha[] {
  return dibujo.flechas.map((f) => ({
    id: `${f.desde}-${f.hacia}`,
    source: String(f.desde),
    target: String(f.hacia),
    data: { etiqueta: f.etiqueta },
  }));
}

function LienzoInterno({ codigo, version, dibujo, oficinas, requisitos, editable, estados, alto }: PropsLienzo) {
  const avisar = useAviso();
  const rf = useReactFlow<Caja, Flecha>();
  const marco = useRef<HTMLDivElement>(null);
  const nombre = useCallback(
    (c: string | null) => (c ? (oficinas.find((o) => o.codigo === c)?.nombre ?? c) : 'Oficina que inicia'),
    [oficinas],
  );
  const [cajas, setCajas, cambiarCajas] = useNodesState<Caja>(aCajas(dibujo, nombre, editable, estados));
  const [flechas, setFlechas, cambiarFlechas] = useEdgesState<Flecha>(aFlechas(dibujo));
  const [base, setBase] = useState(version);
  const [sucio, setSucio] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!sucio) return;
    const avisarSalida = (ev: BeforeUnloadEvent) => ev.preventDefault();
    window.addEventListener('beforeunload', avisarSalida);
    return () => window.removeEventListener('beforeunload', avisarSalida);
  }, [sucio]);

  const alCambiarCajas = useCallback(
    (cambios: NodeChangeset<Caja>) => {
      for (const c of cambios) {
        if (c.type === 'position' || c.type === 'remove' || c.type === 'add' || c.type === 'replace') setSucio(true);
      }
      if (cambios.getByType('remove').length > 0) setError(null);
      cambiarCajas(cambios);
    },
    [cambiarCajas],
  );
  const alCambiarFlechas = useCallback(
    (cambios: EdgeChangeset<Flecha>) => {
      for (const c of cambios) if (c.type === 'remove' || c.type === 'add') setSucio(true);
      cambiarFlechas(cambios);
    },
    [cambiarFlechas],
  );

  const unir = useCallback(
    (c: Connection) => {
      if (!c.source || !c.target || c.source === c.target) return;
      setFlechas((fs) => {
        if (fs.some((f) => f.source === c.source && f.target === c.target)) return fs;
        const desde = cajas.find((n) => n.id === c.source);
        const salen = fs.filter((f) => f.source === c.source).length;
        const etiqueta = desde?.data.clase === 'decision' ? (['Sí', 'No'][salen] ?? 'Otra') : '';
        return [...fs, { id: `${c.source}-${c.target}`, source: c.source, target: c.target, data: { etiqueta } }];
      });
      setSucio(true);
    },
    [cajas, setFlechas],
  );

  const vista = useMemo<Flecha[]>(() => {
    const porId = new Map(cajas.map((n) => [n.id, n]));
    return flechas.map((f) => {
      const a = porId.get(f.source);
      const b = porId.get(f.target);
      const [sh, th] = a && b ? ladosFlecha(centro(a), centro(b)) : ['r', 'l'];
      const etiqueta = f.data?.etiqueta ?? '';
      return {
        ...f,
        sourceHandle: sh,
        targetHandle: th,
        type: 'smoothstep',
        label: etiqueta || undefined,
        labelStyle: { fontWeight: 700, fontSize: 12, fill: '#1b2430' },
        labelBgStyle: { fill: 'white' },
        labelBgPadding: [4, 2] as [number, number],
        markerEnd: { type: MarkerType.ArrowClosed, color: COLORES.flecha, width: 18, height: 18 },
        style: { stroke: f.selected ? '#1f5f99' : COLORES.flecha, strokeWidth: f.selected ? 3 : 2 },
      };
    });
  }, [cajas, flechas]);

  // Alto del lienzo según el dibujo guardado: los recorridos largos (varias filas) tienen más lugar,
  // así las cajas se leen sin zoom. Se calcula una sola vez para que no salte al mover cajas.
  const altoInicial = useMemo(() => {
    const ys = dibujo.nodos.map((n) => n.y ?? 0);
    const filas = ys.length > 0 ? (Math.max(...ys) - Math.min(...ys)) / CELDA.h + 1 : 1;
    return `max(65vh, ${Math.min(1400, Math.round(filas * CELDA.h * 0.9 + 120))}px)`;
  }, [dibujo]);

  const cajaSel = cajas.find((n) => n.selected) ?? null;
  const flechaSel = cajaSel ? null : (flechas.find((f) => f.selected) ?? null);

  const cambiarDatos = (id: string, parche: Partial<DatosCaja>) => {
    setCajas((ns) => ns.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...parche } } : n)));
    setSucio(true);
  };
  const cambiarEtiqueta = (id: string, etiqueta: string) => {
    setFlechas((fs) => fs.map((f) => (f.id === id ? { ...f, data: { etiqueta } } : f)));
    setSucio(true);
  };

  const agregar = (clase: ClaseCaja) => {
    const siguiente = Math.max(0, ...cajas.map((n) => Number(n.id))) + 1;
    const r = marco.current?.getBoundingClientRect();
    const t = TAMANO[clase];
    const p = r ? rf.screenToFlowPosition({ x: r.left + r.width / 2, y: r.top + r.height / 2 }) : { x: 0, y: 0 };
    const nueva: Caja = {
      id: String(siguiente),
      type: clase,
      position: { x: Math.round(p.x - t.w / 2), y: Math.round(p.y - t.h / 2) },
      selected: true,
      data: {
        clase,
        oficina: null,
        tarea: clase === 'fin' ? 'Fin' : clase === 'inicio' ? 'Inicio' : '',
        condiciones: [],
        plazo_dias: null,
        requisitos: [],
        nombreOficina: nombre(null),
        editable: true,
      },
    };
    setCajas((ns) => [...ns.map((n) => ({ ...n, selected: false })), nueva]);
    setFlechas((fs) => fs.map((f) => ({ ...f, selected: false })));
    setSucio(true);
  };

  const borrarCaja = (id: string) => {
    setCajas((ns) => ns.filter((n) => n.id !== id));
    setFlechas((fs) => fs.filter((f) => f.source !== id && f.target !== id));
    setSucio(true);
  };
  const borrarFlecha = (id: string) => {
    setFlechas((fs) => fs.filter((f) => f.id !== id));
    setSucio(true);
  };

  const acomodar = () => {
    const pos = acomodarEnFilas(
      cajas.map((n) => ({ id: n.id, clase: n.data.clase })),
      flechas,
    );
    setCajas((ns) => ns.map((n) => ({ ...n, position: pos[n.id] ?? n.position })));
    setSucio(true);
    window.requestAnimationFrame(() => void rf.fitView({ padding: 0.08, duration: 300 }));
  };

  const descartar = () => {
    setCajas(aCajas(dibujo, nombre, editable, estados));
    setFlechas(aFlechas(dibujo));
    setSucio(false);
    setError(null);
  };

  const guardar = async () => {
    setGuardando(true);
    setError(null);
    const r = await guardarRecorrido(codigo, {
      version_base: base,
      nodos: cajas.map((n) => ({
        orden: Number(n.id),
        clase: n.data.clase,
        oficina: n.data.clase === 'paso' ? n.data.oficina : null,
        tarea: n.data.tarea,
        condiciones: n.data.clase === 'paso' ? n.data.condiciones : [],
        plazo_dias: n.data.clase === 'paso' ? n.data.plazo_dias : null,
        x: Math.round(n.position.x),
        y: Math.round(n.position.y),
      })),
      flechas: flechas.map((f) => ({
        desde: Number(f.source),
        hacia: Number(f.target),
        etiqueta: f.data?.etiqueta ?? '',
      })),
    });
    setGuardando(false);
    if (r.ok) {
      setBase(r.version);
      setSucio(false);
      avisar(r.mensaje);
    } else {
      setError(r.mensaje);
    }
  };

  return (
    <div className="space-y-3">
      {editable && (
        <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Agregar al recorrido">
          <button type="button" className={CLASE_BOTON_SECUNDARIO} onClick={() => agregar('paso')}>
            + Paso
          </button>
          <button type="button" className={CLASE_BOTON_SECUNDARIO} onClick={() => agregar('decision')}>
            + Decisión
          </button>
          <button type="button" className={CLASE_BOTON_SECUNDARIO} onClick={() => agregar('fin')}>
            + Fin
          </button>
          <button type="button" className={CLASE_BOTON_SECUNDARIO} onClick={acomodar}>
            Acomodar en filas
          </button>
          <span className="flex-1" />
          {sucio && <span className="text-sm text-suave">Hay cambios sin guardar.</span>}
          {sucio && (
            <button type="button" className={CLASE_BOTON_SECUNDARIO} onClick={descartar} disabled={guardando}>
              Descartar cambios
            </button>
          )}
          <button type="button" className={CLASE_BOTON_PRINCIPAL} onClick={guardar} disabled={guardando || !sucio}>
            {guardando ? 'Guardando…' : 'Guardar recorrido'}
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="rounded-md border border-error/40 bg-white p-3 text-sm text-error">
          {error}
        </p>
      )}
      <div className="flex flex-col gap-3 lg:flex-row">
        <div
          ref={marco}
          className="min-w-0 flex-1 overflow-hidden rounded-lg border border-borde bg-white"
          style={{ height: alto ?? altoInicial }}
          aria-label="Lienzo del recorrido"
        >
          <ReactFlow<Caja, Flecha>
            nodes={cajas}
            edges={vista}
            nodeTypes={TIPOS_CAJA}
            onNodesChange={alCambiarCajas}
            onEdgesChange={alCambiarFlechas}
            onConnect={unir}
            connectionMode={ConnectionMode.Loose}
            nodesDraggable={editable}
            nodesConnectable={editable}
            elementsSelectable
            deleteKeyCode={editable ? ['Delete'] : null}
            fitView
            fitViewOptions={{ padding: 0.08, minZoom: 0.45 }}
            minZoom={0.2}
            ariaLabelConfig={TEXTOS_LIENZO}
            proOptions={{ hideAttribution: true }}
          >
            <Background gap={20} color="#e6e9f2" />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
        <aside className="w-full shrink-0 rounded-lg border border-borde bg-white p-4 lg:w-80" aria-label="Detalle">
          {cajaSel ? (
            <DetalleCaja
              key={cajaSel.id}
              caja={cajaSel}
              editable={editable}
              oficinas={oficinas}
              requisitos={requisitos}
              salidas={flechas.filter((f) => f.source === cajaSel.id)}
              nombreDe={(id) => cajas.find((n) => n.id === id)}
              cambiar={(p) => cambiarDatos(cajaSel.id, p)}
              cambiarEtiqueta={cambiarEtiqueta}
              borrar={() => borrarCaja(cajaSel.id)}
            />
          ) : flechaSel ? (
            <DetalleFlecha
              key={flechaSel.id}
              flecha={flechaSel}
              desde={cajas.find((n) => n.id === flechaSel.source)}
              hacia={cajas.find((n) => n.id === flechaSel.target)}
              editable={editable}
              cambiarEtiqueta={(e) => cambiarEtiqueta(flechaSel.id, e)}
              borrar={() => borrarFlecha(flechaSel.id)}
            />
          ) : (
            <Ayuda editable={editable} />
          )}
        </aside>
      </div>
    </div>
  );
}

function Ayuda({ editable }: { editable: boolean }) {
  return (
    <div className="space-y-2 text-sm text-suave">
      <p className="font-medium text-tinta">Cómo se lee</p>
      <p>
        El expediente sale del <b>Inicio</b> y sigue las flechas. Cada caja celeste es una oficina y lo que hace. En un{' '}
        <b>rombo</b> la oficina que da el pase contesta la pregunta y el pase va por esa rama. Termina en el <b>Fin</b>.
      </p>
      {editable ? (
        <>
          <p className="font-medium text-tinta">Cómo se arma</p>
          <ul className="list-disc space-y-1 pl-5">
            <li>Agregá cajas con «+ Paso», «+ Decisión» o «+ Fin».</li>
            <li>
              Arrastrá las cajas para acomodarlas, o tocá «Acomodar en filas» para ordenarlas solas, de a cuatro por
              fila.
            </li>
            <li>Para unir dos cajas, arrastrá desde un punto del borde de una hasta la otra.</li>
            <li>Tocá una caja o una flecha para completarla o borrarla.</li>
            <li>Al terminar, «Guardar recorrido». Los expedientes en trámite siguen con el recorrido anterior.</li>
          </ul>
        </>
      ) : (
        <p>Tocá una caja para ver qué pide para dar el pase. Los recorridos los arma Mesa de Entradas.</p>
      )}
    </div>
  );
}

function DetalleCaja({
  caja,
  editable,
  oficinas,
  requisitos,
  salidas,
  nombreDe,
  cambiar,
  cambiarEtiqueta,
  borrar,
}: {
  caja: Caja;
  editable: boolean;
  oficinas: OficinaApi[];
  requisitos: OpcionRequisitoApi[];
  salidas: Flecha[];
  nombreDe: (id: string) => Caja | undefined;
  cambiar: (p: Partial<DatosCaja>) => void;
  cambiarEtiqueta: (id: string, etiqueta: string) => void;
  borrar: () => void;
}) {
  const d = caja.data;
  const activas = oficinas.filter((o) => o.activa);
  const titulo = <p className="text-xs font-semibold uppercase tracking-wide text-suave">{NOMBRE_CLASE[d.clase]}</p>;
  const destino = (f: Flecha) => {
    const n = nombreDe(f.target);
    if (!n) return '';
    if (n.data.clase === 'paso') return n.data.nombreOficina;
    return n.data.clase === 'decision' ? `«${n.data.tarea}»` : NOMBRE_CLASE[n.data.clase];
  };

  if (!editable) {
    return (
      <div className="space-y-2 text-sm">
        {titulo}
        {d.clase === 'paso' && <p className="font-semibold">{d.nombreOficina}</p>}
        <p>{d.tarea}</p>
        {d.clase === 'paso' && (
          <>
            <p className="text-suave">
              {d.requisitos.length > 0 ? `Para pasar: ${d.requisitos.join('; ')}.` : 'Sin requisitos para pasar.'}
            </p>
            <p className="text-suave">
              {d.plazo_dias === null
                ? 'Sin plazo.'
                : `Plazo: ${d.plazo_dias} ${d.plazo_dias === 1 ? 'día hábil' : 'días hábiles'}.`}
            </p>
          </>
        )}
        {d.clase === 'decision' &&
          salidas.map((f) => (
            <p key={f.id} className="text-suave">
              {f.data?.etiqueta}: {destino(f)}
            </p>
          ))}
      </div>
    );
  }

  const aprobacion = d.condiciones.find((c) => c.requisito === 'aprobacion');
  const tiene = (clave: string) => d.condiciones.some((c) => c.requisito === clave);
  const alternar = (op: OpcionRequisitoApi, si: boolean) => {
    const resto = d.condiciones.filter((c) => c.requisito !== op.clave);
    const nueva: CondicionApi = op.lleva_oficina
      ? { requisito: op.clave, oficina: d.oficina ?? activas[0]?.codigo ?? '' }
      : { requisito: op.clave };
    cambiar({ condiciones: si ? [...resto, nueva] : resto });
  };

  return (
    <div className="space-y-3 text-sm">
      {titulo}
      {d.clase === 'paso' && (
        <>
          <div>
            <label htmlFor="c-oficina" className="block font-medium">
              Oficina
            </label>
            <select
              id="c-oficina"
              value={d.oficina ?? ''}
              onChange={(ev) => {
                const of = ev.target.value || null;
                cambiar({
                  oficina: of,
                  nombreOficina: of ? (oficinas.find((o) => o.codigo === of)?.nombre ?? of) : 'Oficina que inicia',
                });
              }}
              className={CLASE_CAMPO}
            >
              <option value="">La oficina que inicia el expediente</option>
              {activas.map((o) => (
                <option key={o.codigo} value={o.codigo}>
                  {o.nombre}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="c-tarea" className="block font-medium">
              Qué hace
            </label>
            <input
              id="c-tarea"
              value={d.tarea}
              maxLength={200}
              placeholder="Por ejemplo: Imputación preventiva"
              onChange={(ev) => cambiar({ tarea: ev.target.value })}
              className={CLASE_CAMPO}
            />
          </div>
          <fieldset>
            <legend className="font-medium">Para dar el pase tiene que estar</legend>
            <p className="text-xs text-suave">Solo lo que el sistema puede comprobar solo.</p>
            <div className="mt-1 max-h-56 space-y-1 overflow-y-auto pr-1">
              {requisitos.map((op) => (
                <div key={op.clave}>
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={tiene(op.clave)}
                      onChange={(ev) => alternar(op, ev.target.checked)}
                    />
                    <span>{op.texto}</span>
                  </label>
                  {op.lleva_oficina && aprobacion && (
                    <select
                      aria-label="Oficina que aprueba"
                      value={aprobacion.oficina ?? ''}
                      onChange={(ev) =>
                        cambiar({
                          condiciones: d.condiciones.map((c) =>
                            c.requisito === 'aprobacion' ? { ...c, oficina: ev.target.value } : c,
                          ),
                        })
                      }
                      className={`${CLASE_CAMPO} ml-6 w-[calc(100%-1.5rem)]`}
                    >
                      {activas.map((o) => (
                        <option key={o.codigo} value={o.codigo}>
                          {o.nombre}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              ))}
            </div>
          </fieldset>
          <div>
            <label htmlFor="c-plazo" className="block font-medium">
              Plazo en días hábiles <span className="font-normal text-suave">(vacío = sin plazo)</span>
            </label>
            <input
              id="c-plazo"
              type="number"
              inputMode="numeric"
              min={1}
              max={365}
              value={d.plazo_dias ?? ''}
              onChange={(ev) => cambiar({ plazo_dias: ev.target.value === '' ? null : Number(ev.target.value) })}
              className={`${CLASE_CAMPO} max-w-32`}
            />
          </div>
        </>
      )}
      {d.clase === 'decision' && (
        <>
          <div>
            <label htmlFor="c-pregunta" className="block font-medium">
              Pregunta
            </label>
            <input
              id="c-pregunta"
              value={d.tarea}
              maxLength={200}
              placeholder="Por ejemplo: ¿Supera el monto de compra directa?"
              onChange={(ev) => cambiar({ tarea: ev.target.value })}
              className={CLASE_CAMPO}
            />
          </div>
          <div>
            <p className="font-medium">Respuestas</p>
            {salidas.length === 0 && (
              <p className="text-suave">Uní el rombo con las cajas de cada respuesta (al menos dos).</p>
            )}
            {salidas.map((f) => (
              <div key={f.id} className="mt-1">
                <label htmlFor={`c-resp-${f.id}`} className="text-xs text-suave">
                  Hacia {destino(f)}
                </label>
                <input
                  id={`c-resp-${f.id}`}
                  value={f.data?.etiqueta ?? ''}
                  maxLength={40}
                  onChange={(ev) => cambiarEtiqueta(f.id, ev.target.value)}
                  className={CLASE_CAMPO}
                />
              </div>
            ))}
          </div>
        </>
      )}
      {(d.clase === 'inicio' || d.clase === 'fin') && (
        <p className="text-suave">
          {d.clase === 'inicio'
            ? 'Desde acá sale el expediente. Uní el inicio con el primer paso.'
            : 'Acá termina el recorrido: la última oficina archiva el expediente.'}
        </p>
      )}
      {d.clase !== 'inicio' && (
        <button type="button" onClick={borrar} className="rounded-md border border-error/40 px-3 py-1.5 text-error">
          Borrar {d.clase === 'paso' ? 'el paso' : d.clase === 'decision' ? 'la decisión' : 'el fin'}
        </button>
      )}
    </div>
  );
}

function DetalleFlecha({
  flecha,
  desde,
  hacia,
  editable,
  cambiarEtiqueta,
  borrar,
}: {
  flecha: Flecha;
  desde?: Caja;
  hacia?: Caja;
  editable: boolean;
  cambiarEtiqueta: (e: string) => void;
  borrar: () => void;
}) {
  const nombre = (n?: Caja) =>
    !n ? '' : n.data.clase === 'paso' ? n.data.nombreOficina : n.data.tarea || NOMBRE_CLASE[n.data.clase];
  const deDecision = desde?.data.clase === 'decision';
  return (
    <div className="space-y-3 text-sm">
      <p className="text-xs font-semibold uppercase tracking-wide text-suave">Flecha</p>
      <p>
        De <b>{nombre(desde)}</b> a <b>{nombre(hacia)}</b>
      </p>
      {deDecision &&
        (editable ? (
          <div>
            <label htmlFor="f-etiqueta" className="block font-medium">
              Respuesta
            </label>
            <input
              id="f-etiqueta"
              value={flecha.data?.etiqueta ?? ''}
              maxLength={40}
              placeholder="Sí"
              onChange={(ev) => cambiarEtiqueta(ev.target.value)}
              className={CLASE_CAMPO}
            />
          </div>
        ) : (
          <p>Respuesta: {flecha.data?.etiqueta}</p>
        ))}
      {editable && (
        <button type="button" onClick={borrar} className="rounded-md border border-error/40 px-3 py-1.5 text-error">
          Borrar la flecha
        </button>
      )}
    </div>
  );
}
