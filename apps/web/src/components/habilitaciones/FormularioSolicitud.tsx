'use client';

import { CheckCircle2, FileUp, Send } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useRef, useState, useTransition, type FormEvent } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import type { RequisitosHabilitacionApi } from '@/lib/habilitaciones';
import { cargarSolicitudManual, presentarSolicitud, type EstadoEnvio } from '@/lib/habilitaciones-acciones';

const CLASE_CAMPO = 'mt-1 w-full rounded-md border border-borde bg-white px-3 py-2';

function Campo({
  nombre,
  etiqueta,
  ayuda,
  opcional,
  ...resto
}: {
  nombre: string;
  etiqueta: string;
  ayuda?: string;
  opcional?: boolean;
} & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <div>
      <label htmlFor={`f-${nombre}`} className="block text-sm font-medium">
        {etiqueta} {opcional && <span className="font-normal text-suave">(opcional)</span>}
      </label>
      <input
        id={`f-${nombre}`}
        name={nombre}
        required={!opcional}
        aria-describedby={ayuda ? `a-${nombre}` : undefined}
        className={CLASE_CAMPO}
        {...resto}
      />
      {ayuda && (
        <p id={`a-${nombre}`} className="mt-1 text-xs text-suave">
          {ayuda}
        </p>
      )}
    </div>
  );
}

function Grupo({ titulo, oculto, children }: { titulo: string; oculto: boolean; children: React.ReactNode }) {
  return (
    <fieldset hidden={oculto} className="rounded-lg border border-borde bg-white p-4 sm:p-5">
      <legend className="px-1 font-semibold">{titulo}</legend>
      <div className="mt-2 grid gap-4 sm:grid-cols-2">{children}</div>
    </fieldset>
  );
}

/** Pasos de la carga desde el área; el formulario público va completo. */
const PASOS = ['Titular y comercio', 'Domicilio y contacto', 'Papeles'];

/** Lista elegible o, si el municipio todavía no cargó la lista, texto libre. */
function Eleccion({
  nombre,
  etiqueta,
  opciones,
  ayuda,
}: {
  nombre: string;
  etiqueta: string;
  opciones: string[];
  ayuda?: string;
}) {
  if (opciones.length === 0) return <Campo nombre={nombre} etiqueta={etiqueta} maxLength={200} ayuda={ayuda} />;
  return (
    <div>
      <label htmlFor={`f-${nombre}`} className="block text-sm font-medium">
        {etiqueta}
      </label>
      <select id={`f-${nombre}`} name={nombre} required defaultValue="" className={CLASE_CAMPO}>
        <option value="" disabled>
          Elegí una opción
        </option>
        {opciones.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
      {ayuda && <p className="mt-1 text-xs text-suave">{ayuda}</p>}
    </div>
  );
}

/**
 * Solicitud de habilitación comercial. En el sitio público exige los papeles obligatorios; desde
 * el área (`manual`) carga una solicitud que llegó en papel y los papeles son opcionales.
 */
export function FormularioSolicitud({ requisitos, manual = false }: { requisitos: RequisitosHabilitacionApi; manual?: boolean }) {
  const [estado, setEstado] = useState<EstadoEnvio | null>(null);
  const [rubro, setRubro] = useState('');
  const [enviando, iniciar] = useTransition();
  const [paso, setPaso] = useState(0);
  const formulario = useRef<HTMLFormElement>(null);
  const router = useRouter();
  const maxBytes = requisitos.archivo_max_mb * 1024 * 1024;
  const requisitosRubro = requisitos.rubros.find((r) => r.nombre === rubro)?.requisitos ?? [];

  const oculto = (n: number) => manual && paso !== n;

  function irA(n: number) {
    setPaso(n);
    requestAnimationFrame(() => formulario.current?.scrollIntoView({ block: 'start' }));
  }

  function alEnviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (manual) {
      // Lo que falta en este paso se marca acá: en un paso escondido el navegador no puede mostrarlo.
      const visibles = [...evento.currentTarget.querySelectorAll<HTMLInputElement | HTMLSelectElement>('input, select')].filter(
        (c) => !c.closest('fieldset')?.hidden,
      );
      if (!visibles.every((c) => c.reportValidity())) return;
      if (paso < PASOS.length - 1) {
        irA(paso + 1);
        return;
      }
    }
    const datos = new FormData(evento.currentTarget);
    for (const [clave, valor] of datos.entries()) {
      if (clave.startsWith('archivo:') && valor instanceof File && valor.size > maxBytes) {
        setEstado({ ok: false, mensaje: `«${valor.name}» supera ${requisitos.archivo_max_mb} MB.` });
        return;
      }
    }
    setEstado(null);
    iniciar(async () => {
      if (manual) {
        const r = await cargarSolicitudManual(datos);
        if (r.ok && r.id) {
          router.push(`/habilitaciones/solicitudes/${r.id}`);
          return;
        }
        setEstado(r);
        return;
      }
      const r = await presentarSolicitud(datos);
      setEstado(r);
      if (r.ok) window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  if (estado?.ok && !manual) {
    return (
      <div role="status" className="rounded-lg border border-borde bg-white p-6">
        <CheckCircle2 aria-hidden className="size-8 text-exito" />
        <h2 className="mt-3 text-xl font-semibold">Solicitud enviada</h2>
        <p className="mt-2 text-suave">{estado.mensaje}</p>
      </div>
    );
  }

  return (
    <form ref={formulario} onSubmit={alEnviar} noValidate={manual} className="scroll-mt-4 space-y-5">
      {manual && (
        <ol aria-label="Pasos" className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
          {PASOS.map((nombre, n) => (
            <li key={nombre} aria-current={n === paso ? 'step' : undefined} className={n === paso ? 'font-medium text-marca-700' : 'text-suave'}>
              {n < paso ? (
                <button type="button" onClick={() => irA(n)} className="underline">
                  {n + 1}. {nombre}
                </button>
              ) : (
                `${n + 1}. ${nombre}`
              )}
            </li>
          ))}
        </ol>
      )}
      {estado && !estado.ok && (
        <p role="alert" className="rounded-md border border-error/30 bg-white px-4 py-3 text-sm text-error">
          {estado.mensaje}
        </p>
      )}

      <Grupo titulo="Titular" oculto={oculto(0)}>
        <Campo nombre="titular_nombre" etiqueta="Nombre" maxLength={120} autoComplete="given-name" />
        <Campo nombre="titular_apellido" etiqueta="Apellido" maxLength={120} autoComplete="family-name" />
        <Campo
          nombre="dni"
          etiqueta="DNI"
          inputMode="numeric"
          maxLength={10}
          placeholder="30123456"
          ayuda="Solo los números, sin puntos."
        />
      </Grupo>

      <Grupo titulo="Comercio" oculto={oculto(0)}>
        <Campo nombre="razon_social" etiqueta="Razón social o nombre del titular" maxLength={200} />
        <Campo nombre="nombre_fantasia" etiqueta="Nombre de fantasía" opcional maxLength={200} />
        <div>
          {requisitos.rubros.length === 0 ? (
            <Campo nombre="rubro" etiqueta="Rubro" maxLength={120} />
          ) : (
            <>
              <label htmlFor="f-rubro" className="block text-sm font-medium">
                Rubro
              </label>
              <select
                id="f-rubro"
                name="rubro"
                required
                value={rubro}
                onChange={(e) => setRubro(e.target.value)}
                className={CLASE_CAMPO}
              >
                <option value="" disabled>
                  Elegí una opción
                </option>
                {requisitos.rubros.map((r) => (
                  <option key={r.nombre} value={r.nombre}>
                    {r.nombre}
                  </option>
                ))}
              </select>
            </>
          )}
          {requisitosRubro.length > 0 && (
            <div className="mt-2 rounded-md bg-fondo p-3 text-sm">
              <p className="font-medium">Para este rubro también se pide:</p>
              <ul className="mt-1 list-disc pl-5">
                {requisitosRubro.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </Grupo>

      <Grupo titulo="Domicilio del local" oculto={oculto(1)}>
        <Eleccion nombre="calle" etiqueta="Calle" opciones={requisitos.calles} />
        <Campo nombre="numero" etiqueta="Número" maxLength={20} placeholder="123 o S/N" />
        <Campo
          nombre="nomenclatura_catastral"
          etiqueta="Nomenclatura catastral"
          inputMode="numeric"
          maxLength={20}
          placeholder="041234567890"
          ayuda="Los 12 números que figuran arriba a la derecha en la boleta de Contribución sobre Inmuebles."
        />
      </Grupo>

      <Grupo titulo="Contacto" oculto={oculto(1)}>
        <Campo nombre="telefono" etiqueta="Teléfono" type="tel" maxLength={40} autoComplete="tel" placeholder="264 4123456" />
        <Campo
          nombre="email"
          etiqueta="Correo electrónico"
          type="email"
          maxLength={255}
          autoComplete="email"
          ayuda={
            manual
              ? 'Al titular le llega el número de solicitud y el enlace para seguir el trámite.'
              : 'Ahí te llega el número de solicitud, el enlace para seguir el trámite y todos los avisos.'
          }
        />
      </Grupo>

      {requisitos.documentos.length > 0 && (
        <fieldset hidden={oculto(2)} className="rounded-lg border border-borde bg-white p-4 sm:p-5">
          <legend className="px-1 font-semibold">Papeles</legend>
          <p className="text-sm text-suave">
            PDF o foto (JPG, PNG, WebP) de hasta {requisitos.archivo_max_mb} MB cada uno.
            {manual && ' Desde el área los papeles son opcionales: se pueden pedir después con «Falta documentación».'}
          </p>
          <ul className="mt-3 divide-y divide-borde">
            {requisitos.documentos.map((d) => (
              <li key={d.id} className="py-3">
                <label htmlFor={`archivo-${d.id}`} className="flex items-center gap-1 font-medium">
                  <FileUp aria-hidden className="size-4" />
                  {d.nombre}{' '}
                  <span className="text-sm font-normal text-suave">({d.obligatorio && !manual ? 'obligatorio' : 'opcional'})</span>
                </label>
                {d.descripcion && <p className="text-sm text-suave">{d.descripcion}</p>}
                <CampoArchivo
                  id={`archivo-${d.id}`}
                  name={`archivo:${d.id}`}
                  accept="application/pdf,image/jpeg,image/png,image/webp"
                  required={d.obligatorio && !manual}
                />
              </li>
            ))}
          </ul>
        </fieldset>
      )}

      {/* Campo trampa para robots: las personas no lo ven. */}
      <div aria-hidden className="absolute -left-[9999px] h-0 overflow-hidden">
        <label htmlFor="f-apodo">No completar</label>
        <input id="f-apodo" name="apodo" tabIndex={-1} autoComplete="off" />
      </div>

      <div className="flex justify-end gap-3">
        {manual && paso > 0 && (
          <button
            type="button"
            disabled={enviando}
            onClick={() => irA(paso - 1)}
            className="rounded-md border border-borde bg-white px-5 py-3 hover:bg-fondo disabled:opacity-60"
          >
            Anterior
          </button>
        )}
        <button
          type="submit"
          disabled={enviando}
          className="inline-flex items-center gap-2 rounded-md bg-marca-600 px-5 py-3 font-medium text-white hover:bg-marca-700 disabled:opacity-60"
        >
          {manual && paso < PASOS.length - 1 ? (
            'Siguiente'
          ) : (
            <>
              <Send aria-hidden className="size-4" />
              {enviando ? 'Enviando…' : manual ? 'Cargar solicitud' : 'Enviar solicitud'}
            </>
          )}
        </button>
      </div>
    </form>
  );
}
