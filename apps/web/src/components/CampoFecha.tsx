'use client';

import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';

import {
  acomodarFecha,
  acomodarHora,
  completarFecha,
  errorFecha,
  errorHora,
  fechaCalendario,
  hoySanJuan,
  leerFecha,
  leerHora,
  MESES,
  semanasDelMes,
  sumarDias,
  sumarMeses,
} from '@/lib/fechas';

/** Vuelve al valor inicial cuando el formulario se vacía (React lo hace después de cada envío). */
function useAlVaciar(campo: React.RefObject<HTMLInputElement | null>, volver: () => void) {
  const ultimo = useRef(volver);
  useEffect(() => {
    ultimo.current = volver;
  });
  useEffect(() => {
    const form = campo.current?.form;
    if (!form) return;
    const alVaciar = () => ultimo.current();
    form.addEventListener('reset', alVaciar);
    return () => form.removeEventListener('reset', alVaciar);
  }, [campo]);
}

export interface PropsCampoFecha {
  id: string;
  /** Con nombre, viaja en el formulario como `aaaa-mm-dd`. */
  name?: string;
  /** Valor manejado desde afuera (`aaaa-mm-dd` o ''); si no, usar `defaultValue`. */
  value?: string;
  defaultValue?: string;
  /** Recibe `aaaa-mm-dd`, o '' mientras la fecha está incompleta. */
  alCambiar?: (iso: string) => void;
  required?: boolean;
  readOnly?: boolean;
  min?: string;
  max?: string;
  className?: string;
  'aria-describedby'?: string;
}

/**
 * Campo de fecha día/mes/año, igual en cualquier equipo. El campo de fecha del navegador se ve en el
 * idioma de cada computadora (en inglés, mes/día/año) y no se puede cambiar desde la página. Se
 * escribe la fecha o se elige en el calendario.
 */
export function CampoFecha({
  id,
  name,
  value,
  defaultValue = '',
  alCambiar,
  required,
  readOnly,
  min,
  max,
  className = '',
  'aria-describedby': descripcion,
}: PropsCampoFecha) {
  const inicial = value ?? defaultValue;
  const [texto, setTexto] = useState(() => fechaCalendario(inicial));
  // Último valor conocido de afuera: si cambia por otra vía (no por lo escrito acá), se muestra.
  const [conocido, setConocido] = useState(inicial);
  if (value !== undefined && value !== conocido) {
    setConocido(value);
    setTexto(fechaCalendario(value));
  }
  const campo = useRef<HTMLInputElement>(null);
  const iso = leerFecha(texto);
  const error = errorFecha(texto, min, max);

  useEffect(() => campo.current?.setCustomValidity(error), [error]);
  useAlVaciar(campo, () => {
    if (value === undefined) setTexto(fechaCalendario(defaultValue));
  });

  // El ancho y los márgenes van en el marco, para que el botón del calendario quede dentro del campo.
  const clases = className.split(' ');
  const delMarco = clases.filter((c) => /^(m[tblrxy]?|w|max-w|min-w)-/.test(c));
  const marco = delMarco.some((c) => c.startsWith('w-')) ? delMarco : [...delMarco, 'w-40'];

  function poner(nuevo: string) {
    const isoNuevo = leerFecha(nuevo);
    setTexto(nuevo);
    if (isoNuevo === iso) return;
    setConocido(isoNuevo);
    alCambiar?.(isoNuevo);
  }

  return (
    <span className={`relative block ${marco.join(' ')}`}>
      <input
        ref={campo}
        id={id}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        placeholder="dd/mm/aaaa"
        required={required}
        readOnly={readOnly}
        value={texto}
        onChange={(e) => poner(acomodarFecha(e.target.value))}
        onBlur={() => poner(completarFecha(texto))}
        aria-describedby={descripcion}
        className={`${clases.filter((c) => !delMarco.includes(c)).join(' ')} w-full pr-9`}
      />
      {name && <input type="hidden" name={name} value={iso} />}
      {!readOnly && (
        <Calendario
          ancla={campo}
          elegida={iso}
          min={min}
          max={max}
          vaciable={!required}
          alElegir={(f) => {
            poner(fechaCalendario(f));
            campo.current?.focus();
          }}
        />
      )}
    </span>
  );
}

const DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'];
const BOTON_MES = 'rounded p-1.5 hover:bg-fondo disabled:opacity-30';

/** Botón que abre el calendario del mes. Va por encima de las ventanas (`popover`). */
function Calendario({
  ancla,
  elegida,
  min,
  max,
  vaciable,
  alElegir,
}: {
  ancla: React.RefObject<HTMLInputElement | null>;
  elegida: string;
  min?: string;
  max?: string;
  vaciable: boolean;
  alElegir: (iso: string) => void;
}) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const [abierto, setAbierto] = useState(false);
  const [dia, setDia] = useState(''); // día con el foco; su mes es el que se ve
  const [enfocar, setEnfocar] = useState(false);
  const fuera = (f: string) => (!!min && f < min) || (!!max && f > max);

  useEffect(() => {
    if (!abierto || !enfocar) return;
    panel.current?.querySelector<HTMLButtonElement>(`[data-dia="${dia}"]`)?.focus();
  }, [abierto, enfocar, dia]);

  // Queda pegado al campo: si la página se mueve por debajo, se cierra.
  useEffect(() => {
    if (!abierto) return;
    const cerrar = (e: Event) => {
      if (!panel.current?.contains(e.target as Node)) panel.current?.hidePopover();
    };
    window.addEventListener('scroll', cerrar, true);
    window.addEventListener('resize', cerrar);
    return () => {
      window.removeEventListener('scroll', cerrar, true);
      window.removeEventListener('resize', cerrar);
    };
  }, [abierto]);

  function abrir() {
    const p = panel.current;
    const caja = ancla.current?.getBoundingClientRect();
    if (!p?.showPopover || !caja) return;
    let desde = elegida || hoySanJuan();
    if (max && desde > max) desde = max;
    if (min && desde < min) desde = min;
    setDia(desde);
    setEnfocar(true);
    p.showPopover();
    const alto = 340;
    const abajo = caja.bottom + 4;
    p.style.top = `${abajo + alto > window.innerHeight ? Math.max(4, caja.top - alto - 4) : abajo}px`;
    p.style.left = `${Math.max(4, Math.min(caja.left, window.innerWidth - 292))}px`;
  }

  function mover(f: string, conFoco = false) {
    if (!f) return;
    setEnfocar(conFoco);
    setDia(f);
  }

  function elegir(f: string) {
    panel.current?.hidePopover();
    alElegir(f);
  }

  function alTeclear(e: React.KeyboardEvent) {
    const pasos: Record<string, () => string> = {
      ArrowLeft: () => sumarDias(dia, -1),
      ArrowRight: () => sumarDias(dia, 1),
      ArrowUp: () => sumarDias(dia, -7),
      ArrowDown: () => sumarDias(dia, 7),
      PageUp: () => sumarMeses(dia, -1),
      PageDown: () => sumarMeses(dia, 1),
    };
    const paso = pasos[e.key];
    if (!paso) return;
    e.preventDefault();
    mover(paso(), true);
  }

  const hoy = abierto ? hoySanJuan() : '';
  const [anio, mes] = dia.split('-').map(Number);
  return (
    <>
      <button
        type="button"
        onClick={abrir}
        aria-label="Abrir el calendario"
        aria-expanded={abierto}
        aria-controls={id}
        className="absolute top-1/2 right-1 -translate-y-1/2 rounded p-1.5 text-suave hover:text-tinta print:hidden"
      >
        <CalendarDays aria-hidden className="size-4" />
      </button>
      <div
        ref={panel}
        id={id}
        popover="auto"
        role="dialog"
        aria-label="Elegir fecha"
        onToggle={(e) => setAbierto(e.newState === 'open')}
        className="fixed inset-auto m-0 w-72 rounded-lg border border-borde bg-white p-3 text-sm font-normal text-tinta shadow-lg"
      >
        {abierto && dia && (
          <>
            <div className="flex items-center justify-between">
              <button type="button" className={BOTON_MES} aria-label="Mes anterior" onClick={() => mover(sumarMeses(dia, -1))}>
                <ChevronLeft aria-hidden className="size-4" />
              </button>
              <span aria-live="polite" className="font-medium">
                {MESES[(mes ?? 1) - 1]} de {anio}
              </span>
              <button type="button" className={BOTON_MES} aria-label="Mes siguiente" onClick={() => mover(sumarMeses(dia, 1))}>
                <ChevronRight aria-hidden className="size-4" />
              </button>
            </div>
            <table className="mt-2 w-full text-center" onKeyDown={alTeclear}>
              <thead>
                <tr>
                  {DIAS.map((d) => (
                    <th key={d} scope="col" abbr={d} className="py-1 text-xs font-normal text-suave">
                      {d.slice(0, 2)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {semanasDelMes(dia).map((semana, i) => (
                  <tr key={i}>
                    {semana.map((f, j) => (
                      <td key={f ?? j} className="p-0">
                        {f && (
                          <button
                            type="button"
                            data-dia={f}
                            tabIndex={f === dia ? 0 : -1}
                            // `aria-disabled` y no `disabled`: las flechas del teclado pasan por estos días.
                            aria-disabled={fuera(f)}
                            aria-pressed={f === elegida}
                            aria-current={f === hoy ? 'date' : undefined}
                            aria-label={`${Number(f.slice(8))} de ${MESES[(mes ?? 1) - 1]} de ${anio}`}
                            onClick={() => !fuera(f) && elegir(f)}
                            className={`size-9 rounded ${
                              f === elegida
                                ? 'bg-marca-600 font-medium text-white'
                                : fuera(f)
                                  ? 'cursor-not-allowed text-suave/40'
                                  : `hover:bg-marca-50 ${f === hoy ? 'font-semibold text-marca-600' : ''}`
                            }`}
                          >
                            {Number(f.slice(8))}
                          </button>
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-2 flex justify-between">
              {vaciable ? (
                <button type="button" className="rounded px-2 py-1 text-suave hover:bg-fondo" onClick={() => elegir('')}>
                  Borrar
                </button>
              ) : (
                <span />
              )}
              {!fuera(hoy) && (
                <button type="button" className="rounded px-2 py-1 text-marca-600 hover:bg-fondo" onClick={() => elegir(hoy)}>
                  Hoy
                </button>
              )}
            </div>
          </>
        )}
      </div>
    </>
  );
}

/** Hora de 24 horas (hh:mm), sin a. m. / p. m., igual en cualquier equipo. */
export function CampoHora({
  id,
  name,
  value,
  alCambiar,
  required,
  className = '',
  'aria-label': etiqueta,
  'aria-describedby': descripcion,
}: {
  id: string;
  name?: string;
  value: string;
  /** Recibe lo escrito tal cual; `leerHora` lo convierte. */
  alCambiar: (texto: string) => void;
  required?: boolean;
  className?: string;
  'aria-label'?: string;
  'aria-describedby'?: string;
}) {
  const campo = useRef<HTMLInputElement>(null);
  const error = errorHora(value);
  useEffect(() => campo.current?.setCustomValidity(error), [error]);
  return (
    <>
      <input
        ref={campo}
        id={id}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        placeholder="hh:mm"
        maxLength={5}
        required={required}
        value={value}
        onChange={(e) => alCambiar(acomodarHora(e.target.value))}
        onBlur={() => alCambiar(leerHora(value) || value)}
        aria-label={etiqueta}
        aria-describedby={descripcion}
        className={className}
      />
      {name && <input type="hidden" name={name} value={leerHora(value)} />}
    </>
  );
}

/** Fecha y hora; viaja en el formulario como `aaaa-mm-ddThh:mm`. */
export function CampoFechaHora({
  id,
  name,
  defaultValue = '',
  required,
  className = '',
}: {
  id: string;
  name: string;
  defaultValue?: string;
  required?: boolean;
  className?: string;
}) {
  const [fechaInicial = '', horaInicial = ''] = defaultValue.split('T');
  const [fecha, setFecha] = useState(fechaInicial);
  const [hora, setHora] = useState(horaInicial);
  const enviado = useRef<HTMLInputElement>(null);
  useAlVaciar(enviado, () => {
    setFecha(fechaInicial);
    setHora(horaInicial);
  });
  const horaLeida = leerHora(hora);
  return (
    <div className="flex flex-wrap gap-2">
      <CampoFecha id={id} value={fecha} alCambiar={setFecha} required={required} className={className} />
      <CampoHora
        id={`${id}-hora`}
        value={hora}
        alCambiar={setHora}
        required={required || !!fecha}
        aria-label="Hora"
        className={`${className} max-w-24`}
      />
      <input ref={enviado} type="hidden" name={name} value={fecha && horaLeida ? `${fecha}T${horaLeida}` : ''} />
    </div>
  );
}

/** Mes y año; viaja en el formulario como `aaaa-mm`. */
export function CampoMes({
  id,
  name,
  defaultValue,
  className = '',
}: {
  id: string;
  name: string;
  defaultValue: string;
  className?: string;
}) {
  const [mes, setMes] = useState(defaultValue.slice(5, 7));
  const [anio, setAnio] = useState(defaultValue.slice(0, 4));
  return (
    <span className="flex gap-2">
      <select id={id} value={mes} onChange={(e) => setMes(e.target.value)} className={className}>
        {MESES.map((m, i) => (
          <option key={m} value={String(i + 1).padStart(2, '0')}>
            {m}
          </option>
        ))}
      </select>
      <input
        type="text"
        inputMode="numeric"
        aria-label="Año"
        required
        pattern="[12]\d{3}"
        title="Escribí el año con cuatro cifras, por ejemplo 2026."
        maxLength={4}
        value={anio}
        onChange={(e) => setAnio(e.target.value.replace(/\D/g, ''))}
        className={`${className} w-20`}
      />
      <input type="hidden" name={name} value={`${anio}-${mes}`} />
    </span>
  );
}
