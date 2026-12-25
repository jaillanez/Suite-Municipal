import { Download } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';
import { redirect } from 'next/navigation';

import { elegida, Pestanas } from '@/components/Pestanas';
import {
  claseEstadoDdjj,
  cuitConGuiones,
  type DeclaracionApi,
  type ListasDdjjApi,
  type MiDeclaracionApi,
  type PasoDdjj,
  pasoDdjj,
  PASOS_DDJJ,
} from '@/lib/declaraciones';
import { fechaCalendario } from '@/lib/fechas';
import { leerPortal } from '@/lib/portal/api';

import { BOTON, BOTON_SECUNDARIO, Etiqueta, NoSePudo, TARJETA, Volver } from '../../Piezas';
import { PasoDatos } from '../PasoDatos';
import { Recorrido } from '../Recorrido';
import { Presentar, Rectificar, SubirPapel } from './Pasos';

export const metadata: Metadata = { title: 'Mi declaración jurada' };

type Formulario = { listas: ListasDdjjApi; archivo_max_mb: number };

export default async function MiDeclaracion({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ paso?: string; ver?: string }>;
}) {
  const id = encodeURIComponent((await params).id);
  const { paso, ver } = await searchParams;
  const aca = `/mi-cuenta/declaraciones/${id}`;
  const [r, formulario] = await Promise.all([
    leerPortal<MiDeclaracionApi>(`/declaraciones/${id}`, aca),
    leerPortal<Formulario>('/declaraciones/formulario', aca),
  ]);
  if (!r.ok) return <NoSePudo mensaje={r.mensaje} />;
  if (!formulario.ok) return <NoSePudo mensaje={formulario.mensaje} />;
  const { declaracion: d, ejercicio } = r.datos;
  const { resumen } = d;

  return (
    <div className="mx-auto max-w-3xl">
      <div className={r.datos.se_corrige ? 'max-sm:hidden' : ''}>
        <Volver href="/mi-cuenta?ver=declaracion" />
      </div>
      <div className="flex sm:mt-2 flex-wrap items-center gap-x-3 gap-y-1">
        <h1 className="text-xl font-bold sm:text-2xl tracking-tight text-marca-900">
          Declaración jurada {resumen.ejercicio}
        </h1>
        <Etiqueta clase={claseEstadoDdjj(resumen.estado)}>{resumen.estado_etiqueta}</Etiqueta>
      </div>
      <p className="mt-1 text-sm text-suave">
        {resumen.presentada_el
          ? `N.º ${resumen.numero}, presentada el ${fechaCalendario(resumen.presentada_el)}${resumen.fuera_de_termino ? ', fuera de término' : ''}.`
          : `Vence el ${fechaCalendario(ejercicio.vence_el)}.`}
        {d.rectifica && ` Corrige la n.º ${d.rectifica}.`}
      </p>
      {d.motivo && (
        <section className="mt-3 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm">
          <h2 className="font-semibold">Mensaje del municipio</h2>
          <p className="mt-1 max-h-40 overflow-y-auto whitespace-pre-line">{d.motivo}</p>
        </section>
      )}
      {r.datos.se_corrige ? (
        <Pasos r={r.datos} id={id} aca={aca} pedido={paso} formulario={formulario.datos} />
      ) : (
        <Presentada r={r.datos} id={id} aca={aca} ver={ver} />
      )}
    </div>
  );
}

function Pasos({
  r,
  id,
  aca,
  pedido,
  formulario,
}: {
  r: MiDeclaracionApi;
  id: string;
  aca: string;
  pedido?: string;
  formulario: Formulario;
}) {
  const d = r.declaracion;
  const maxMb = formulario.archivo_max_mb;
  const cargados = (papel: string) => d.papeles.filter((p) => p.papel === papel).map((p) => p.nombre);
  const firmada = cargados('firmada').length > 0;
  const { paso, hasta } = pasoDdjj(
    {
      completar: r.completar,
      firmada,
      faltaPapel: r.faltan.length > (firmada ? 0 : 1),
      observada: d.resumen.estado === 'OBSERVADA',
    },
    pedido,
  );
  // Fijo en la dirección: al subir la hoja firmada no salta solo al paso que sigue.
  if (!pedido) redirect(`${aca}?paso=${paso}`);
  const n = PASOS_DDJJ.findIndex((p) => p.clave === paso);
  const atras = n === 0 ? '/mi-cuenta?ver=declaracion' : `${aca}?paso=${PASOS_DDJJ[n - 1]!.clave}`;
  const papel = (clave: string, etiqueta: string, opcional = false) => (
    <SubirPapel
      key={clave}
      id={id}
      papel={clave}
      etiqueta={etiqueta}
      opcional={opcional}
      cargados={cargados(clave)}
      maxMb={maxMb}
    />
  );
  return (
    <>
      <Recorrido paso={paso} hasta={hasta} base={aca} />
      {(paso === 'comercio' || paso === 'declarado' || paso === 'firmante') && (
        <PasoDatos
          key={paso}
          id={id}
          parte={paso}
          ejercicio={r.ejercicio}
          listas={formulario.listas}
          valores={d.datos}
          atras={atras}
        />
      )}
      {paso === 'firmar' && (
        <>
          <p className="mt-2 text-sm">Imprimila, firmala a mano y sacale una foto. O firmá el PDF con firma digital.</p>
          <a href={`${aca}/hoja`} target="_blank" rel="noreferrer" className={`mt-4 ${BOTON_SECUNDARIO}`}>
            <Download aria-hidden className="size-4" />
            Descargar para firmar
          </a>
          <div className="mt-4 border-y border-borde">{papel('firmada', 'Declaración jurada firmada')}</div>
        </>
      )}
      {paso === 'papeles' && (
        <>
          <p className="mt-1 text-sm text-suave">PDF o foto de hasta {maxMb} MB cada uno.</p>
          <div className="mt-2 divide-y divide-borde border-y border-borde">
            {papel('constancia', 'Constancia de inscripción en ARCA')}
            {papel('iva', 'Declaración jurada de IVA de diciembre', !r.ejercicio.iva_obligatoria)}
            {r.pide_poder && papel('poder', 'Poder o acta que acredita al firmante')}
            {papel('otro', 'Otro papel', true)}
          </div>
        </>
      )}
      {paso === 'presentar' && (
        <>
          <Datos d={d} cambiar={aca} />
          <Presentar id={id} faltan={r.faltan} atras={atras} />
        </>
      )}
      {(paso === 'firmar' || paso === 'papeles') && (
        <div className="mt-5 flex justify-between gap-3">
          <Link href={atras} className={BOTON_SECUNDARIO}>
            Atrás
          </Link>
          <Link href={`${aca}?paso=${PASOS_DDJJ[n + 1]!.clave}`} className={BOTON}>
            Seguir
          </Link>
        </div>
      )}
    </>
  );
}

function Presentada({ r, id, aca, ver }: { r: MiDeclaracionApi; id: string; aca: string; ver?: string }) {
  const d = r.declaracion;
  const pestanas = [
    { clave: 'declarado', titulo: 'Lo que declaraste' },
    { clave: 'papeles', titulo: 'Papeles', cantidad: d.papeles.length },
  ];
  const actual = elegida(pestanas, ver);
  return (
    <>
      <div className="mt-4 flex flex-wrap gap-3">
        {d.resumen.numero && (
          <a href={`${aca}/comprobante`} target="_blank" rel="noreferrer" className={BOTON}>
            <Download aria-hidden className="size-4" />
            Descargar comprobante
          </a>
        )}
        {r.se_rectifica && <Rectificar id={id} />}
      </div>
      <div className="mt-4">
        <Pestanas base={aca} pestanas={pestanas} actual={actual} />
      </div>
      <section aria-label={pestanas.find((p) => p.clave === actual)?.titulo} className={`mt-4 ${TARJETA}`}>
        {actual === 'declarado' ? (
          <Datos d={d} />
        ) : (
          <ul className="-my-2 divide-y divide-borde text-sm">
            {d.papeles.map((p) => (
              <li key={p.id} className="break-words py-2">
                {p.etiqueta}
                <span className="block text-suave">{p.nombre}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

/** Lo declarado, por paso. Con `cambiar`, cada parte lleva a su paso y se ven los papeles. */
function Datos({ d, cambiar }: { d: DeclaracionApi; cambiar?: string }) {
  const { datos } = d;
  const grupos: { paso: PasoDdjj; titulo: string; lineas: string[] }[] = [
    {
      paso: 'comercio',
      titulo: 'Comercio',
      lineas: [datos.comercio, datos.nombre, `CUIT ${cuitConGuiones(datos.cuit)}`, datos.domicilio],
    },
    {
      paso: 'declarado',
      titulo: 'Declarado',
      lineas: [d.actividad, ...d.declarado.map((x) => `${x.etiqueta}: ${x.valor}`), datos.aclaracion].filter(Boolean),
    },
    { paso: 'firmante', titulo: 'Firma', lineas: [`${datos.firmante} (${d.caracter.toLowerCase()})`] },
  ];
  if (cambiar) {
    const firmada = d.papeles.some((p) => p.papel === 'firmada');
    const otros = d.papeles.filter((p) => p.papel !== 'firmada').map((p) => p.etiqueta);
    grupos.push(
      { paso: 'firmar', titulo: 'Hoja firmada', lineas: [firmada ? 'Subida' : 'Sin subir'] },
      { paso: 'papeles', titulo: 'Papeles', lineas: [otros.join(', ') || 'Sin subir'] },
    );
  }
  return (
    <dl className={`divide-y divide-borde text-sm ${cambiar ? 'mt-2 border-y border-borde' : '-my-2.5'}`}>
      {grupos.map((g) => (
        <div key={g.paso} className="grid grid-cols-[6rem_1fr_auto] gap-x-3 py-2.5">
          <dt className="text-suave">{g.titulo}</dt>
          <dd className="min-w-0 break-words">
            {g.lineas.map((l, n) => (
              <span key={n} className={`block ${n === 0 ? 'font-medium' : ''}`}>
                {l}
              </span>
            ))}
          </dd>
          {cambiar && (
            <dd>
              <Link href={`${cambiar}?paso=${g.paso}`} className="text-marca-700 underline">
                Cambiar<span className="sr-only"> {g.titulo.toLowerCase()}</span>
              </Link>
            </dd>
          )}
        </div>
      ))}
    </dl>
  );
}
