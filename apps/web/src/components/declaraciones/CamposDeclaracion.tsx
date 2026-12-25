'use client';

import { useId, useState } from 'react';

import { CLASE_CAMPO } from '@/lib/clases';
import { cuitConGuiones, type DatosDdjjApi, type EjercicioDdjjApi, type ListasDdjjApi } from '@/lib/declaraciones';
import { aTexto } from '@/lib/presupuesto';

type Valores = Partial<DatosDdjjApi>;

function Campo({
  nombre,
  etiqueta,
  ayuda,
  opcional = false,
  ancho = false,
  ...resto
}: {
  nombre: string;
  etiqueta: string;
  ayuda?: string;
  opcional?: boolean;
  ancho?: boolean;
} & React.InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div className={ancho ? 'sm:col-span-2' : undefined}>
      <label htmlFor={id} className="text-sm font-medium">
        {etiqueta}
        {opcional && <span className="font-normal text-suave"> (opcional)</span>}
      </label>
      <input
        id={id}
        name={nombre}
        required={!opcional}
        aria-describedby={ayuda ? `${id}-a` : undefined}
        className={CLASE_CAMPO}
        {...resto}
      />
      {ayuda && (
        <p id={`${id}-a`} className="mt-1 text-xs text-suave">
          {ayuda}
        </p>
      )}
    </div>
  );
}

function Grupo({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <fieldset className="mt-6 first:mt-0">
      <legend className="font-semibold">{titulo}</legend>
      <div className="mt-3 grid gap-4 sm:grid-cols-2">{children}</div>
    </fieldset>
  );
}

/** Lo que se declara. Lo usan el portal del comercio y la carga en papel de la oficina. */
export function CamposDeclaracion({
  ejercicio,
  listas,
  valores = {},
  enPapel = false,
}: {
  ejercicio: EjercicioDdjjApi;
  listas: ListasDdjjApi;
  valores?: Valores;
  /** Carga en papel: el contacto es opcional. Por internet, los avisos van al correo de la cuenta. */
  enPapel?: boolean;
}) {
  const [actividad, setActividad] = useState(valores.actividad ?? 'general');
  const [situacion, setSituacion] = useState(valores.situacion ?? 'diciembre');
  const id = useId();
  const combustibles = actividad === 'combustibles';
  const anterior = ejercicio.anio - 1;
  const periodos = [
    { valor: 'diciembre', etiqueta: `Diciembre de ${anterior}` },
    { valor: 'estacional', etiqueta: `Mi actividad es estacional: promedio mensual de ${anterior}` },
    ...(combustibles ? [{ valor: 'primer_mes', etiqueta: 'Recién abro: primer mes completo de actividad' }] : []),
  ];
  const elegida = periodos.some((p) => p.valor === situacion) ? situacion : 'diciembre';
  const iva = ejercicio.sin_iva ? 'Sin IVA. Ejemplo: 12.500.000,00' : 'Con IVA. Ejemplo: 12.500.000,00';
  const importe = { inputMode: 'decimal', maxLength: 25, autoComplete: 'off' } as const;

  return (
    <>
      <Grupo titulo="El comercio">
        <Campo
          nombre="cuit"
          etiqueta="CUIT"
          inputMode="numeric"
          maxLength={15}
          placeholder="30-12345678-9"
          defaultValue={cuitConGuiones(valores.cuit ?? '')}
        />
        <Campo
          nombre="nombre"
          etiqueta="Nombre o razón social, como figura en ARCA"
          maxLength={200}
          defaultValue={valores.nombre}
        />
        <Campo nombre="comercio" etiqueta="Nombre del comercio" maxLength={200} defaultValue={valores.comercio} />
        <Campo
          nombre="numero_comercio"
          etiqueta="Número de comercio"
          opcional
          maxLength={20}
          defaultValue={valores.numero_comercio}
        />
        <Campo nombre="domicilio" etiqueta="Domicilio del local" ancho maxLength={300} defaultValue={valores.domicilio} />
      </Grupo>

      <Grupo titulo="Lo que declarás">
        <div className="sm:col-span-2">
          <label htmlFor={`${id}-act`} className="text-sm font-medium">
            Actividad
          </label>
          <select
            id={`${id}-act`}
            name="actividad"
            value={actividad}
            onChange={(e) => setActividad(e.target.value)}
            className={CLASE_CAMPO}
          >
            {listas.actividades.map((a) => (
              <option key={a.valor} value={a.valor}>
                {a.etiqueta}
              </option>
            ))}
          </select>
          <p className="mt-1 text-xs text-suave">Si tu actividad no tiene nombre propio en la lista, es Régimen General.</p>
        </div>
        <div role="radiogroup" aria-label="Período" className="space-y-2 sm:col-span-2">
          {periodos.map((p) => (
            <label key={p.valor} className="flex items-start gap-2 text-sm">
              <input
                type="radio"
                name="situacion"
                value={p.valor}
                checked={elegida === p.valor}
                onChange={() => setSituacion(p.valor)}
                className="mt-0.5 size-4 accent-marca-600"
              />
              {p.etiqueta}
            </label>
          ))}
        </div>
        {combustibles ? (
          <>
            <Campo nombre="ventas" etiqueta="Ventas de combustible" ayuda={iva} {...importe} defaultValue={aTexto(valores.ventas)} />
            <Campo nombre="compras" etiqueta="Compras de combustible" ayuda={iva} {...importe} defaultValue={aTexto(valores.compras)} />
          </>
        ) : (
          <Campo nombre="importe" etiqueta="Facturación del período" ayuda={iva} {...importe} defaultValue={aTexto(valores.importe)} />
        )}
        {actividad === 'educativo' && (
          <Campo
            nombre="alumnos"
            etiqueta="Cantidad de alumnos"
            inputMode="numeric"
            maxLength={6}
            defaultValue={valores.alumnos ?? ''}
          />
        )}
        <div className="sm:col-span-2">
          <label htmlFor={`${id}-acl`} className="text-sm font-medium">
            Aclaración<span className="font-normal text-suave"> (opcional)</span>
          </label>
          <textarea
            id={`${id}-acl`}
            name="aclaracion"
            rows={2}
            maxLength={1000}
            defaultValue={valores.aclaracion}
            className={CLASE_CAMPO}
          />
        </div>
      </Grupo>

      <Grupo titulo="Quién firma">
        <Campo nombre="firmante" etiqueta="Nombre y apellido" maxLength={200} defaultValue={valores.firmante} />
        <Campo nombre="dni" etiqueta="DNI" inputMode="numeric" maxLength={12} defaultValue={valores.dni} />
        <div>
          <label htmlFor={`${id}-car`} className="text-sm font-medium">
            Firma como
          </label>
          <select id={`${id}-car`} name="caracter" defaultValue={valores.caracter ?? 'titular'} className={CLASE_CAMPO}>
            {listas.caracteres.map((c) => (
              <option key={c.valor} value={c.valor}>
                {c.etiqueta}
              </option>
            ))}
          </select>
        </div>
        <Campo nombre="telefono" etiqueta="Teléfono" opcional={enPapel} type="tel" maxLength={50} defaultValue={valores.telefono} />
        {enPapel && (
          <Campo
            nombre="correo"
            etiqueta="Correo para los avisos"
            type="email"
            maxLength={254}
            opcional
            defaultValue={valores.correo}
          />
        )}
      </Grupo>
    </>
  );
}
