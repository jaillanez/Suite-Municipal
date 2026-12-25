import { Download } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { claseEstadoDdjj, cuitConGuiones, type DeclaracionApi, type MiDeclaracionApi } from '@/lib/declaraciones';
import { fechaCalendario } from '@/lib/fechas';
import { leerPortal } from '@/lib/portal/api';

import { BOTON, BOTON_SECUNDARIO, Etiqueta, NoSePudo, TARJETA, Volver } from '../../Piezas';
import { Presentar, Rectificar, SubirPapel } from './Pasos';

export const metadata: Metadata = { title: 'Mi declaración jurada' };

export default async function MiDeclaracion({ params }: { params: Promise<{ id: string }> }) {
  const id = encodeURIComponent((await params).id);
  const aca = `/mi-cuenta/declaraciones/${id}`;
  const [r, formulario] = await Promise.all([
    leerPortal<MiDeclaracionApi>(`/declaraciones/${id}`, aca),
    leerPortal<{ archivo_max_mb: number }>('/declaraciones/formulario', aca),
  ]);
  if (!r.ok) return <NoSePudo mensaje={r.mensaje} />;
  if (!formulario.ok) return <NoSePudo mensaje={formulario.mensaje} />;
  const { declaracion: d, ejercicio } = r.datos;
  const { resumen } = d;
  const maxMb = formulario.datos.archivo_max_mb;
  const cargados = (papel: string) => d.papeles.filter((p) => p.papel === papel).map((p) => p.nombre);
  const papel = (clave: string, etiqueta: string, opcional = false) => (
    <SubirPapel id={id} papel={clave} etiqueta={etiqueta} opcional={opcional} cargados={cargados(clave)} maxMb={maxMb} />
  );

  return (
    <div className="mx-auto max-w-3xl">
      <Volver />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-marca-900">Declaración jurada {resumen.ejercicio}</h1>
        <Etiqueta clase={claseEstadoDdjj(resumen.estado)}>{resumen.estado_etiqueta}</Etiqueta>
      </div>
      <p className="mt-1 text-sm text-suave">
        {resumen.presentada_el
          ? `N.º ${resumen.numero}, presentada el ${fechaCalendario(resumen.presentada_el)}${resumen.fuera_de_termino ? ', fuera de término' : ''}.`
          : `Vence el ${fechaCalendario(ejercicio.vence_el)}.`}
        {d.rectifica && ` Corrige la n.º ${d.rectifica}.`}
      </p>
      {d.motivo && (
        <section className="mt-5 rounded-2xl border border-amber-300 bg-amber-50 p-5">
          <h2 className="font-semibold">Mensaje del municipio</h2>
          <p className="mt-1 whitespace-pre-line text-sm">{d.motivo}</p>
        </section>
      )}

      {r.datos.se_corrige ? (
        <ol className="mt-5 space-y-4">
          <Paso n={1} titulo="Revisá los datos">
            <Datos d={d} />
            <Link href={`${aca}/datos`} className={`mt-4 ${BOTON_SECUNDARIO}`}>
              Cambiar los datos
            </Link>
          </Paso>
          <Paso n={2} titulo="Imprimila y firmala">
            <p className="text-sm">
              Firmala a mano y sacale una foto, o firmá el PDF con firma digital. Si cambiás los datos, hay que volver a
              firmarla.
            </p>
            <a href={`${aca}/hoja`} target="_blank" rel="noreferrer" className={`mt-4 ${BOTON_SECUNDARIO}`}>
              <Download aria-hidden className="size-4" />
              Descargar para firmar
            </a>
          </Paso>
          <Paso n={3} titulo="Subí los papeles">
            <p className="text-sm text-suave">PDF o foto de hasta {maxMb} MB cada uno.</p>
            <div className="divide-y divide-borde">
              {papel('firmada', 'Declaración jurada firmada')}
              {papel('constancia', 'Constancia de inscripción en ARCA')}
              {papel('iva', 'Declaración jurada de IVA de diciembre', !ejercicio.iva_obligatoria)}
              {r.datos.pide_poder && papel('poder', 'Poder o acta que acredita al firmante')}
              {papel('otro', 'Otro papel', true)}
            </div>
          </Paso>
          <Paso n={4} titulo="Presentala">
            <Presentar id={id} faltan={r.datos.faltan} />
          </Paso>
        </ol>
      ) : (
        <>
          <section className={`mt-5 ${TARJETA}`}>
            <h2 className="font-semibold">Lo que declaraste</h2>
            <Datos d={d} />
            <h3 className="mt-5 text-sm font-medium">Papeles</h3>
            <ul className="mt-1 text-sm">
              {d.papeles.map((p) => (
                <li key={p.id} className="break-words py-0.5">
                  {p.etiqueta}: <span className="text-suave">{p.nombre}</span>
                </li>
              ))}
            </ul>
          </section>
          <div className="mt-5 flex flex-wrap gap-3">
            {resumen.numero && (
              <a href={`${aca}/comprobante`} target="_blank" rel="noreferrer" className={BOTON}>
                <Download aria-hidden className="size-4" />
                Descargar comprobante
              </a>
            )}
            {r.datos.se_rectifica && <Rectificar id={id} />}
          </div>
        </>
      )}
    </div>
  );
}

function Paso({ n, titulo, children }: { n: number; titulo: string; children: React.ReactNode }) {
  return (
    <li className={TARJETA}>
      <h2 className="flex items-center gap-3 text-lg font-semibold text-marca-900">
        <span className="grid size-7 shrink-0 place-items-center rounded-full bg-marca-600 text-sm text-white">{n}</span>
        {titulo}
      </h2>
      <div className="mt-3">{children}</div>
    </li>
  );
}

function Datos({ d }: { d: DeclaracionApi }) {
  const filas = [
    ['Comercio', d.datos.comercio],
    ['Titular', `${d.datos.nombre} · CUIT ${cuitConGuiones(d.datos.cuit)}`],
    ['Domicilio', d.datos.domicilio],
    ['Actividad', d.actividad],
    ...d.declarado.map((x) => [x.etiqueta, x.valor]),
    ...(d.datos.aclaracion ? [['Aclaración', d.datos.aclaracion]] : []),
    ['Firma', `${d.datos.firmante} (${d.caracter.toLowerCase()})`],
  ];
  return (
    <dl className="mt-2 divide-y divide-borde text-sm">
      {filas.map(([etiqueta, valor]) => (
        <div key={etiqueta} className="grid gap-x-4 py-2 sm:grid-cols-[14rem_1fr]">
          <dt className="text-suave">{etiqueta}</dt>
          <dd className="break-words font-medium">{valor}</dd>
        </div>
      ))}
    </dl>
  );
}
