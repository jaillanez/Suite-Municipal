'use client';

import { CheckCircle2, FileUp, Send } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useState, useTransition, type FormEvent } from 'react';

import type { ArchivoProveedorApi, DatosProveedorApi, RequisitosProveedorApi } from '@/lib/api';
import { enviarInscripcion, type EstadoEnvio } from '@/lib/proveedores/acciones';

interface Props {
  requisitos: RequisitosProveedorApi;
  /** Con token, el formulario corrige una inscripción observada; sin token, presenta una nueva. */
  token?: string;
  inicial?: DatosProveedorApi;
  rubrosIniciales?: string[];
  presentados?: ArchivoProveedorApi[];
}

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

function Grupo({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <fieldset className="rounded-lg border border-borde bg-white p-4 sm:p-5">
      <legend className="px-1 font-semibold">{titulo}</legend>
      <div className="mt-2 grid gap-4 sm:grid-cols-2">{children}</div>
    </fieldset>
  );
}

export function FormularioInscripcion({ requisitos, token, inicial, rubrosIniciales, presentados }: Props) {
  const router = useRouter();
  const [estado, setEstado] = useState<EstadoEnvio | null>(null);
  const [enviando, iniciar] = useTransition();
  const correccion = Boolean(token);
  const maxBytes = requisitos.archivo_max_mb * 1024 * 1024;

  function alEnviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const formulario = evento.currentTarget;
    const datos = new FormData(formulario);
    if (datos.getAll('rubros').length === 0) {
      setEstado({ ok: false, mensaje: 'Elegí al menos un rubro.' });
      return;
    }
    for (const [clave, valor] of datos.entries()) {
      if (clave.startsWith('archivo:') && valor instanceof File && valor.size > maxBytes) {
        setEstado({ ok: false, mensaje: `«${valor.name}» supera ${requisitos.archivo_max_mb} MB.` });
        return;
      }
    }
    setEstado(null);
    iniciar(async () => {
      const resultado = await enviarInscripcion(token ?? null, datos);
      setEstado(resultado);
      if (resultado.ok) {
        window.scrollTo({ top: 0, behavior: 'smooth' });
        if (correccion) router.refresh();
      }
    });
  }

  if (estado?.ok && !correccion) {
    return (
      <div role="status" className="rounded-lg border border-borde bg-white p-6">
        <CheckCircle2 aria-hidden className="size-8 text-exito" />
        <h2 className="mt-3 text-xl font-semibold">Solicitud enviada</h2>
        <p className="mt-2 text-suave">{estado.mensaje}</p>
      </div>
    );
  }

  const presentadoPorDoc = new Map((presentados ?? []).map((a) => [a.documento_id, a]));
  const iniciales = new Set(rubrosIniciales ?? []);

  return (
    <form onSubmit={alEnviar} className="space-y-5" noValidate={false}>
      {estado && (
        <p
          role={estado.ok ? 'status' : 'alert'}
          className={`rounded-md border px-4 py-3 text-sm ${
            estado.ok ? 'border-exito/30 bg-white text-exito' : 'border-error/30 bg-white text-error'
          }`}
        >
          {estado.mensaje}
        </p>
      )}

      <Grupo titulo="Identificación">
        <Campo
          nombre="cuit"
          etiqueta="CUIT"
          inputMode="numeric"
          placeholder="20-12345678-6"
          maxLength={13}
          pattern="[0-9\- ]{11,13}"
          defaultValue={inicial?.cuit_formateado}
          readOnly={correccion}
          ayuda={correccion ? 'El CUIT no se puede cambiar.' : 'Los 11 números, con o sin guiones.'}
        />
        <Campo
          nombre="razon_social"
          etiqueta="Razón social o nombre y apellido"
          maxLength={200}
          autoComplete="organization"
          defaultValue={inicial?.razon_social}
        />
        <Campo
          nombre="nombre_fantasia"
          etiqueta="Nombre de fantasía"
          opcional
          maxLength={200}
          defaultValue={inicial?.nombre_fantasia}
        />
      </Grupo>

      <Grupo titulo="Domicilio fiscal">
        <Campo
          nombre="domicilio_fiscal"
          etiqueta="Calle y número"
          maxLength={200}
          autoComplete="street-address"
          defaultValue={inicial?.domicilio_fiscal}
        />
        <Campo nombre="localidad" etiqueta="Localidad" maxLength={100} defaultValue={inicial?.localidad} />
        <Campo nombre="provincia" etiqueta="Provincia" maxLength={60} defaultValue={inicial?.provincia} />
        <Campo
          nombre="codigo_postal"
          etiqueta="Código postal"
          maxLength={8}
          autoComplete="postal-code"
          defaultValue={inicial?.codigo_postal}
        />
      </Grupo>

      <Grupo titulo="Contacto">
        <Campo
          nombre="telefono"
          etiqueta="Teléfono"
          type="tel"
          maxLength={30}
          autoComplete="tel"
          defaultValue={inicial?.telefono}
        />
        <Campo
          nombre="email"
          etiqueta="Correo electrónico"
          type="email"
          maxLength={200}
          autoComplete="email"
          defaultValue={inicial?.email}
          ayuda="Ahí te llega el enlace para seguir el trámite y todos los avisos."
        />
      </Grupo>

      <Grupo titulo="Datos fiscales">
        <div>
          <label htmlFor="f-condicion_iva" className="block text-sm font-medium">
            Condición frente al IVA
          </label>
          <select
            id="f-condicion_iva"
            name="condicion_iva"
            required
            defaultValue={inicial?.condicion_iva ?? ''}
            className={CLASE_CAMPO}
          >
            <option value="" disabled>
              Elegí una opción
            </option>
            {requisitos.condiciones_iva.map((c) => (
              <option key={c.valor} value={c.valor}>
                {c.etiqueta}
              </option>
            ))}
          </select>
        </div>
        <Campo
          nombre="ingresos_brutos"
          etiqueta="Número de Ingresos Brutos"
          maxLength={30}
          defaultValue={inicial?.ingresos_brutos}
        />
      </Grupo>

      <fieldset className="rounded-lg border border-borde bg-white p-4 sm:p-5">
        <legend className="px-1 font-semibold">Rubros</legend>
        <p className="text-sm text-suave">Marcá todo lo que le podés vender al municipio.</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {requisitos.rubros.map((r) => (
            <label key={r.id} className="flex items-start gap-2 text-sm">
              <input type="checkbox" name="rubros" value={r.id} defaultChecked={iniciales.has(r.id)} className="mt-0.5" />
              {r.nombre}
            </label>
          ))}
        </div>
      </fieldset>

      {requisitos.documentos.length > 0 && (
        <fieldset className="rounded-lg border border-borde bg-white p-4 sm:p-5">
          <legend className="px-1 font-semibold">Papeles</legend>
          <p className="text-sm text-suave">
            Archivos {requisitos.tipos_archivo.join(', ')} de hasta {requisitos.archivo_max_mb} MB cada uno.
          </p>
          <ul className="mt-3 divide-y divide-borde">
            {requisitos.documentos.map((d) => {
              const previo = presentadoPorDoc.get(d.id);
              const obligatorioAhora = d.obligatorio && !previo;
              return (
                <li key={d.id} className="py-3">
                  <p className="font-medium">
                    {d.nombre}{' '}
                    <span className="text-sm font-normal text-suave">
                      ({d.obligatorio ? 'obligatorio' : 'opcional'})
                    </span>
                  </p>
                  {d.descripcion && <p className="text-sm text-suave">{d.descripcion}</p>}
                  {previo && (
                    <p className="mt-1 text-sm">
                      Ya presentado: {previo.nombre_archivo}. Adjuntá otro solo si lo querés reemplazar.
                    </p>
                  )}
                  <div className="mt-2 grid gap-3 sm:grid-cols-2">
                    <div>
                      <label htmlFor={`archivo-${d.id}`} className="flex items-center gap-1 text-sm font-medium">
                        <FileUp aria-hidden className="size-4" />
                        {previo ? 'Reemplazar archivo' : 'Archivo'}
                      </label>
                      <input
                        id={`archivo-${d.id}`}
                        name={`archivo:${d.id}`}
                        type="file"
                        accept="application/pdf,image/jpeg,image/png"
                        required={obligatorioAhora}
                        className="mt-1 block w-full text-sm"
                      />
                    </div>
                    {d.exige_vencimiento && (
                      <div>
                        <label htmlFor={`vence-${d.id}`} className="block text-sm font-medium">
                          Fecha de vencimiento del papel
                        </label>
                        <input
                          id={`vence-${d.id}`}
                          name={`vencimiento:${d.id}`}
                          type="date"
                          required={obligatorioAhora}
                          className={CLASE_CAMPO}
                        />
                      </div>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </fieldset>
      )}

      <div className="flex justify-end">
        <button
          type="submit"
          disabled={enviando}
          className="inline-flex items-center gap-2 rounded-md bg-marca-600 px-5 py-3 font-medium text-white hover:bg-marca-700 disabled:opacity-60"
        >
          <Send aria-hidden className="size-4" />
          {enviando ? 'Enviando…' : correccion ? 'Enviar corrección' : 'Enviar solicitud'}
        </button>
      </div>
    </form>
  );
}
