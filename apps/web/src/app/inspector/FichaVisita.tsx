'use client';

import { MapPin } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { Dictado } from '@/components/Dictado';
import { CLASE_CAMPO } from '@/lib/clases';
import { CARDINALES, type ParadaApi } from '@/lib/comercio';
import { fechaCalendario, hoySanJuan } from '@/lib/fechas';
import { VERSION_ACTA, descargoCargado, textoActa } from '@/lib/inspector/acta';
import { type Inspector, type Paquete, almacenDelNavegador as almacen } from '@/lib/inspector/almacen';
import type { ComercioLocal } from '@/lib/inspector/buscar';
import { type Fotos, type Visita, clavePropia, encolarVisita } from '@/lib/inspector/cola';
import { marcarParada } from '@/lib/inspector/jornada';

import { Firma } from './Firma';
import { prepararFoto } from './fotos';

type Respuesta = Visita['control'][number]['respuesta'];
type EstadoFirma = Visita['firma']['estado'];

const RESPUESTAS: [Respuesta, string][] = [
  ['cumple', 'Cumple'],
  ['no_cumple', 'No cumple'],
  ['no_corresponde', 'No corresponde'],
];
const FIRMAS: [EstadoFirma, string][] = [
  ['firmada', 'Firmó'],
  ['se_nego', 'Se negó a firmar'],
  ['sin_autorizado', 'No había nadie autorizado'],
];

interface Borrador {
  clave: string;
  razon_social: string;
  titular: string;
  dni_propietario: string;
  nombre_fantasia: string;
  calle: string;
  numero: string;
  cardinal: string;
  nomenclatura_catastral: string;
  control: Record<string, { respuesta: Respuesta | ''; nota: string }>;
  gps: { lat: number; lon: number } | null;
  fachada: string;
  boleta: string;
  firma: EstadoFirma | '';
  /** El dibujo vale solo para el texto que se leyó: si después cambia algo, hay que firmar de nuevo. */
  dibujo: { png: string; texto: string; firmado_en: string } | null;
  firmante: string;
  firmante_dni: string;
  motivo: string;
}

function vacio(comercio?: ComercioLocal): Borrador {
  return {
    clave: clavePropia(),
    razon_social: comercio?.nombre ?? '',
    titular: comercio?.titular ?? '',
    dni_propietario: '',
    nombre_fantasia: '',
    calle: '',
    numero: '',
    cardinal: 'SIN',
    nomenclatura_catastral: '',
    control: {},
    gps: null,
    fachada: '',
    boleta: '',
    firma: '',
    dibujo: null,
    firmante: '',
    firmante_dni: '',
    motivo: '',
  };
}

const TITULO = 'font-semibold';
const SECCION = 'space-y-3 rounded-lg border border-borde bg-white p-4';
const CAMPO = `${CLASE_CAMPO} min-h-12 text-base`;
const OPCION = 'min-h-11 rounded-md border px-3 text-sm font-medium';
const elegida = (si: boolean) => (si ? 'border-marca-600 bg-marca-50 text-marca-900' : 'border-borde bg-white');

export function FichaVisita(p: {
  /** Dónde se guarda lo que se va escribiendo. */
  borrador: string;
  inspector: Inspector;
  paquete: Paquete;
  parada?: ParadaApi | undefined;
  comercio?: ComercioLocal | undefined;
  alGuardar: () => Promise<void>;
}) {
  const [inicial, setInicial] = useState<Borrador | null>(null);
  const { borrador, comercio } = p;
  // Solo al abrir: si mientras tanto se actualiza el padrón, no se pisa lo que se está escribiendo.
  const alAbrir = useRef(comercio);
  useEffect(() => {
    void almacen
      .leer<Borrador>(borrador)
      .catch(() => undefined)
      .then((b) => setInicial(b ?? vacio(alAbrir.current)));
  }, [borrador]);
  if (!inicial) return <p className="text-suave">Cargando…</p>;
  return <Formulario {...p} inicial={inicial} />;
}

function Formulario({
  borrador,
  inspector,
  paquete,
  parada,
  comercio,
  alGuardar,
  inicial,
}: Parameters<typeof FichaVisita>[0] & { inicial: Borrador }) {
  const [d, setD] = useState(inicial);
  const [error, setError] = useState('');
  const [guardando, setGuardando] = useState(false);
  const cerrada = useRef(false);
  const poner = (cambio: Partial<Borrador>) => {
    setError('');
    setD((x) => ({ ...x, ...cambio }));
  };

  // Lo escrito queda en el celular: si entra una llamada y se cierra el navegador, no se pierde.
  useEffect(() => {
    if (d === inicial) return;
    const reloj = setTimeout(() => {
      if (!cerrada.current) void almacen.guardar(borrador, d).catch(() => undefined);
    }, 400);
    return () => clearTimeout(reloj);
  }, [borrador, d, inicial]);

  const nombre = d.razon_social || d.nombre_fantasia || comercio?.nombre || parada?.nombre || 'Comercio';
  const enPadron = comercio?.domicilio || parada?.domicilio || '';
  const puedeFirmar = descargoCargado(paquete.descargo);
  const acta = useMemo(
    () =>
      textoActa({
        fecha: fechaCalendario(hoySanJuan()),
        nombre,
        domicilio: d.calle.trim()
          ? [d.calle.trim(), d.numero.trim(), d.cardinal !== 'SIN' ? d.cardinal : ''].filter(Boolean).join(' ')
          : enPadron,
        inscripcion: comercio?.inscripto ? comercio.inscripcion : '',
        inspector: inspector.nombre,
        hallazgos: paquete.control.map((i) => {
          const r = d.control[i.id];
          return {
            item: i.texto,
            respuesta: RESPUESTAS.find(([v]) => v === r?.respuesta)?.[1] ?? 'Sin responder',
            nota: r?.respuesta === 'no_cumple' ? r.nota.trim() : '',
          };
        }),
        descargo: paquete.descargo,
      }),
    [nombre, enPadron, d.calle, d.numero, d.cardinal, d.control, comercio, inspector, paquete],
  );
  const dibujo = d.dibujo?.texto === acta ? d.dibujo : null;
  const hayQueRepetir = d.dibujo !== null && !dibujo;

  async function sacarFoto(cual: 'fachada' | 'boleta', archivo: File | undefined) {
    if (!archivo) return;
    setError('');
    try {
      poner({ [cual]: await prepararFoto(archivo) });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo leer la foto.');
    }
  }

  function tomarUbicacion() {
    setError('');
    navigator.geolocation.getCurrentPosition(
      (pos) => poner({ gps: { lat: pos.coords.latitude, lon: pos.coords.longitude } }),
      () => setError('No se pudo tomar la ubicación. Revisá que el celular la tenga prendida y permitida.'),
      { enableHighAccuracy: true, timeout: 15_000 },
    );
  }

  async function guardar() {
    if (!d.firma) return setError('Elegí si firmó, se negó a firmar o no había nadie autorizado.');
    const firmada = d.firma === 'firmada';
    if (firmada && !dibujo) return setError('Falta la firma.');
    if (firmada && !d.firmante.trim()) return setError('Falta la aclaración de quien firmó.');
    setError('');
    setGuardando(true);
    const visita: Visita = {
      clave: d.clave,
      padron_id: comercio?.id ?? parada?.padron_id ?? null,
      fecha: new Date().toISOString(),
      lat: d.gps?.lat ?? null,
      lon: d.gps?.lon ?? null,
      identidad: {
        razon_social: d.razon_social.trim(),
        titular: d.titular.trim(),
        dni_propietario: d.dni_propietario.trim(),
        nombre_fantasia: d.nombre_fantasia.trim(),
      },
      domicilio: {
        calle: d.calle.trim(),
        numero: d.numero.trim(),
        cardinal: d.cardinal,
        nomenclatura_catastral: d.nomenclatura_catastral.trim(),
      },
      control: paquete.control.flatMap((i) => {
        const r = d.control[i.id];
        if (!r?.respuesta) return [];
        return [{ item_id: i.id, respuesta: r.respuesta, nota: r.respuesta === 'no_cumple' ? r.nota.trim() : '' }];
      }),
      firma: {
        estado: d.firma,
        texto: acta,
        version: VERSION_ACTA,
        nombre: firmada ? d.firmante.trim() : '',
        dni: firmada ? d.firmante_dni.trim() : '',
        motivo: firmada ? '' : d.motivo.trim(),
        firmado_en: firmada && dibujo ? dibujo.firmado_en : null,
      },
    };
    const fotos: Fotos = {
      ...(d.fachada ? { fachada: d.fachada } : {}),
      ...(d.boleta ? { boleta: d.boleta } : {}),
      ...(firmada && dibujo ? { firma: dibujo.png } : {}),
    };
    try {
      await encolarVisita(almacen, inspector.id, nombre, visita, fotos);
      if (parada) {
        // Si ya había marcado conforme o con observaciones, se conserva.
        const visitada = parada.resultado === 'visitada';
        await marcarParada(almacen, inspector.id, parada, {
          resultado: 'visitada',
          conforme: visitada ? parada.conforme : null,
          observaciones: visitada ? parada.observaciones : '',
          visita: d.clave,
        });
      }
      cerrada.current = true;
      await almacen.borrar(borrador);
      await alGuardar();
    } catch {
      setGuardando(false);
      setError('No se pudo guardar en el celular. Revisá que tenga espacio libre y probá de nuevo.');
    }
  }

  const texto = (
    clave: 'razon_social' | 'titular' | 'dni_propietario' | 'nombre_fantasia' | 'numero' | 'nomenclatura_catastral' | 'firmante' | 'firmante_dni',
    etiqueta: string,
    numerico = false,
  ) => (
    <label className="block text-sm font-medium">
      {etiqueta}
      <input
        value={d[clave]}
        maxLength={clave.includes('dni') ? 20 : 200}
        inputMode={numerico ? 'numeric' : 'text'}
        autoComplete="off"
        onChange={(e) => poner({ [clave]: e.target.value })}
        className={CAMPO}
      />
    </label>
  );

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void guardar();
      }}
      className="space-y-4"
    >
      <div>
        <h2 className="text-lg font-semibold">{comercio?.nombre ?? parada?.nombre ?? 'Comercio que no está en el padrón'}</h2>
        {enPadron && <p className="text-sm text-suave">Domicilio cargado: {enPadron}</p>}
      </div>

      <section aria-labelledby="v-id" className={SECCION}>
        <h3 id="v-id" className={TITULO}>
          Identidad
        </h3>
        {texto('razon_social', 'Razón social')}
        {texto('titular', 'Nombre y apellido del propietario')}
        {texto('dni_propietario', 'DNI del propietario', true)}
        {texto('nombre_fantasia', 'Nombre de fantasía')}
      </section>

      <section aria-labelledby="v-dom" className={SECCION}>
        <h3 id="v-dom" className={TITULO}>
          Domicilio
        </h3>
        <label className="block text-sm font-medium">
          Calle
          <input
            value={d.calle}
            maxLength={200}
            list="v-calles"
            autoComplete="off"
            onChange={(e) => poner({ calle: e.target.value })}
            className={CAMPO}
          />
        </label>
        <datalist id="v-calles">
          {paquete.calles.map((c) => (
            <option key={c.id} value={c.nombre} />
          ))}
        </datalist>
        <div className="grid grid-cols-2 gap-3">
          {texto('numero', 'Número', true)}
          <label className="block text-sm font-medium">
            Cardinal
            <select value={d.cardinal} onChange={(e) => poner({ cardinal: e.target.value })} className={CAMPO}>
              {Object.entries(CARDINALES).map(([valor, etiqueta]) => (
                <option key={valor} value={valor}>
                  {etiqueta}
                </option>
              ))}
            </select>
          </label>
        </div>
        {texto('nomenclatura_catastral', 'Nomenclatura catastral (12 dígitos, boleta de Contribución sobre Inmuebles)', true)}
      </section>

      {paquete.control.length > 0 && (
        <section aria-labelledby="v-req" className={SECCION}>
          <h3 id="v-req" className={TITULO}>
            Requisitos
          </h3>
          {paquete.control.map((i) => {
            const r = d.control[i.id] ?? { respuesta: '' as const, nota: '' };
            const cambiar = (c: Partial<typeof r>) => poner({ control: { ...d.control, [i.id]: { ...r, ...c } } });
            return (
              <fieldset key={i.id} className="border-t border-borde pt-3 first-of-type:border-t-0">
                <legend className="float-left mb-2 w-full font-medium">{i.texto}</legend>
                <div className="clear-both flex flex-wrap gap-2">
                  {RESPUESTAS.map(([valor, etiqueta]) => (
                    <button
                      key={valor}
                      type="button"
                      aria-pressed={r.respuesta === valor}
                      onClick={() => cambiar({ respuesta: r.respuesta === valor ? '' : valor })}
                      className={`${OPCION} ${elegida(r.respuesta === valor)}`}
                    >
                      {etiqueta}
                    </button>
                  ))}
                </div>
                {r.respuesta === 'no_cumple' && (
                  <>
                    <label className="mt-2 block text-sm font-medium" htmlFor={`v-nota-${i.id}`}>
                      Qué pasa (por ejemplo, matafuego vencido)
                    </label>
                    {/* Sin `value`: el dictado escribe directo en el campo. */}
                    <input
                      id={`v-nota-${i.id}`}
                      defaultValue={r.nota}
                      maxLength={200}
                      onInput={(e) => cambiar({ nota: e.currentTarget.value })}
                      className={CAMPO}
                    />
                    <Dictado campo={`v-nota-${i.id}`} etiqueta="la nota" />
                  </>
                )}
              </fieldset>
            );
          })}
        </section>
      )}

      <section aria-labelledby="v-reg" className={SECCION}>
        <h3 id="v-reg" className={TITULO}>
          Fotos y ubicación
        </h3>
        <Foto id="v-fachada" etiqueta="Foto de la fachada" foto={d.fachada} alElegir={(f) => void sacarFoto('fachada', f)} />
        <Foto id="v-boleta" etiqueta="Foto de la boleta" foto={d.boleta} alElegir={(f) => void sacarFoto('boleta', f)} />
        <button
          type="button"
          onClick={tomarUbicacion}
          className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-md border border-borde font-medium"
        >
          <MapPin aria-hidden className="size-5" />
          {d.gps ? 'Ubicación tomada. Tomar de nuevo' : 'Tomar la ubicación'}
        </button>
      </section>

      <section aria-labelledby="v-firma" className={SECCION}>
        <h3 id="v-firma" className={TITULO}>
          Firma
        </h3>
        {!puedeFirmar && (
          <p role="alert" className="text-sm text-error">
            Comercio todavía no cargó dónde se presenta un descargo: no se puede firmar. La visita se guarda sin firma.
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          {FIRMAS.map(([valor, etiqueta]) => (
            <button
              key={valor}
              type="button"
              disabled={valor === 'firmada' && !puedeFirmar}
              aria-pressed={d.firma === valor}
              onClick={() => poner({ firma: valor })}
              className={`${OPCION} disabled:opacity-50 ${elegida(d.firma === valor)}`}
            >
              {etiqueta}
            </button>
          ))}
        </div>
        {d.firma === 'firmada' && puedeFirmar && (
          <>
            <p className="whitespace-pre-wrap rounded-md bg-fondo p-3 text-sm">{acta}</p>
            {hayQueRepetir && (
              <p role="alert" className="text-sm text-error">
                Cambió el acta después de la firma: tiene que firmar de nuevo.
              </p>
            )}
            <Firma
              key={acta}
              inicial={dibujo?.png ?? ''}
              alCambiar={(png) =>
                poner({ dibujo: png ? { png, texto: acta, firmado_en: new Date().toISOString() } : null })
              }
            />
            {texto('firmante', 'Aclaración (nombre y apellido)')}
            {texto('firmante_dni', 'DNI de quien firma', true)}
          </>
        )}
        {(d.firma === 'se_nego' || d.firma === 'sin_autorizado') && (
          <div>
            <label htmlFor="v-motivo" className="text-sm font-medium">
              Motivo
            </label>
            <input
              id="v-motivo"
              defaultValue={d.motivo}
              maxLength={1000}
              onInput={(e) => poner({ motivo: e.currentTarget.value })}
              className={CAMPO}
            />
            <Dictado campo="v-motivo" etiqueta="el motivo" />
          </div>
        )}
      </section>

      {error && (
        <p role="alert" className="rounded-lg border border-borde bg-white p-3 text-error">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={guardando}
        className="min-h-12 w-full rounded-md bg-marca-600 px-3 font-medium text-white disabled:opacity-60"
      >
        {guardando ? 'Guardando…' : 'Guardar la visita'}
      </button>
    </form>
  );
}

function Foto({
  id,
  etiqueta,
  foto,
  alElegir,
}: {
  id: string;
  etiqueta: string;
  foto: string;
  alElegir: (f: File | undefined) => void;
}) {
  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium">
        {etiqueta}
      </label>
      <CampoArchivo
        id={id}
        accept="image/*"
        capture="environment"
        boton={foto ? 'Cambiar foto' : 'Sacar foto'}
        onChange={(e) => alElegir(e.target.files?.[0])}
      />
      {foto && (
        // eslint-disable-next-line @next/next/no-img-element -- está en el celular, todavía no se subió
        <img src={`data:image/jpeg;base64,${foto}`} alt={etiqueta} className="mt-2 h-32 rounded-md object-cover" />
      )}
    </div>
  );
}
