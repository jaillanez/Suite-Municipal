import { CheckCircle2, CircleAlert } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import { elegida, Pestanas } from '@/components/Pestanas';
import { PorPaginas } from '@/components/PorPaginas';
import { VistaPrevia } from '@/components/VistaPrevia';
import { descripcion, type FichaAntenaApi, type FilaTitularApi, marcaAntena } from '@/lib/antenas';
import { llamarApi } from '@/lib/api';
import { CLASE_CAMPO } from '@/lib/clases';
import { fechaCalendario, fechaHora, hoySanJuan } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../../presupuesto/Accion';
import { VerEnMapa } from '../../rentas/contribuyentes/VerEnMapa';
import { bajaAntena, cargarDeuda, habilitar, liquidarAnual, liquidarHabilitacion, reactivarAntena, subirPapel } from '../acciones';
import { Cargos } from '../Cargos';
import { ANTENAS, leer } from '../datos';
import { FormAntena } from '../FormAntena';
import { Dato, ErrorDeCarga, Estado, Vacio } from '../Partes';
import { Inspeccionar } from './Inspeccionar';

export const metadata: Metadata = { title: 'Antena' };

export default async function FichaAntena({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Record<string, string | string[]>>;
}) {
  const [{ id }, { ver }] = await Promise.all([params, searchParams]);
  const r = await leer<FichaAntenaApi>(`${ANTENAS}/${encodeURIComponent(id)}`, 'No pudimos cargar la antena.');
  if (!r.ok) return <ErrorDeCarga mensaje={r.mensaje} />;
  const f = r.datos;
  const { antena: a, acceso } = f;
  const activa = a.estado !== 'baja';
  const pestanas = [
    { clave: 'datos', titulo: 'Datos' },
    { clave: 'papeles', titulo: 'Papeles', cantidad: f.papeles.filter((p) => p.archivo).length },
    { clave: 'inspecciones', titulo: 'Inspecciones', cantidad: f.inspecciones.length },
    { clave: 'cuenta', titulo: 'Pagos', cantidad: f.cargos.length },
  ];
  const actual = elegida(pestanas, ver);
  const titulares =
    acceso.carga && activa && actual === 'datos'
      ? await llamarApi<FilaTitularApi[]>(`${ANTENAS}/titulares/buscar`, { method: 'POST', body: '{}' }).catch(() => [])
      : [];
  return (
    <div className="space-y-4">
      <header className="rounded-md border border-borde bg-white p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold">
              Antena {a.numero}
              {a.codigo_empresa && ` · ${a.codigo_empresa}`}
            </h2>
            <p className="text-sm">{a.domicilio}</p>
            <Link href={`/antenas/contribuyentes/${f.titular.id}`} className="text-sm text-marca-700 underline">
              {f.titular.nombre}
            </Link>
          </div>
          <Estado marca={marcaAntena(a)} />
        </div>
        {f.falta.length > 0 && (
          <p className="mt-2 flex items-center gap-2 text-sm text-amber-900">
            <CircleAlert aria-hidden className="size-4 shrink-0" />
            Falta completar: {f.falta.join(', ').toLowerCase()}.
          </p>
        )}
      </header>
      <Pestanas base={`/antenas/${a.id}`} pestanas={pestanas} actual={actual} />
      {actual === 'datos' && <Datos f={f} titulares={titulares} />}
      {actual === 'papeles' && <Papeles f={f} />}
      {actual === 'inspecciones' && <Inspecciones f={f} />}
      {actual === 'cuenta' && <Pagos f={f} />}
    </div>
  );
}

function Datos({ f, titulares }: { f: FichaAntenaApi; titulares: FilaTitularApi[] }) {
  const { antena: a, acceso } = f;
  return (
    <div className="space-y-4">
      <dl className="grid gap-x-6 gap-y-3 rounded-md border border-borde bg-white p-4 text-sm sm:grid-cols-2 lg:grid-cols-3">
        <Dato titulo="Estructura">{descripcion(a)}</Dato>
        <Dato titulo="Código (eNB)">{a.codigo_empresa}</Dato>
        <Dato titulo="Ubicación">
          {a.latitud && a.longitud && <VerEnMapa latitud={a.latitud} longitud={a.longitud} />}
        </Dato>
        <Dato titulo="Nomenclatura catastral">{a.nomenclatura}</Dato>
        <Dato titulo={a.existente ? 'Instalada desde' : 'Habilitada el'}>{fechaCalendario(a.habilitada_el)}</Dato>
        <Dato titulo="Presupuesto de la obra">{pesos(a.presupuesto)}</Dato>
        <Dato titulo="Observaciones">{a.observaciones}</Dato>
        {a.baja_el && (
          <Dato titulo={`Dada de baja el ${fechaCalendario(a.baja_el)}`}>{a.motivo_baja}</Dato>
        )}
        <Dato titulo="Último cambio">
          {fechaHora(a.actualizado_en)}, {a.actualizado_por}
        </Dato>
      </dl>
      {acceso.carga && (
        <div className="flex flex-wrap gap-2">
          {a.estado === 'baja' ? (
            <Accion
              accion={reactivarAntena}
              ocultos={{ id: a.id }}
              texto="Volver a activar"
              titulo={`Volver a activar la antena ${a.numero}`}
              descripcion="Vuelve al estado que tenía antes de la baja."
            />
          ) : (
            <>
              <FormAntena titulares={titulares} antena={a} />
              <Accion
                accion={bajaAntena}
                ocultos={{ id: a.id }}
                texto="Dar de baja"
                titulo={`Dar de baja la antena ${a.numero}`}
                descripcion="Deja de pagar la inspección anual. Sus papeles, pagos y deudas se conservan."
                observacion="obligatoria"
                etiquetaObservacion="Motivo"
                variante="peligro"
              />
            </>
          )}
        </div>
      )}
      {a.estado === 'en_tramite' && (
        <section className="rounded-md border border-borde bg-white p-4 text-sm">
          <h3 className="font-semibold">Para habilitarla</h3>
          {f.faltan_para_habilitar.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-5">
              {f.faltan_para_habilitar.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 flex items-center gap-2 text-exito">
              <CheckCircle2 aria-hidden className="size-4" />
              Está todo.
            </p>
          )}
          {f.faltan_para_habilitar.length === 0 && acceso.habilita && (
            <div className="mt-3">
              <Accion
                accion={habilitar}
                ocultos={{ id: a.id }}
                texto="Habilitar"
                titulo={`Habilitar la antena ${a.numero}`}
                variante="principal"
              >
                <label htmlFor="fecha-habilitacion" className="mt-3 block text-sm font-medium">
                  Fecha de habilitación
                </label>
                <CampoFecha id="fecha-habilitacion" name="fecha" defaultValue={hoySanJuan()} max={hoySanJuan()} required className={CLASE_CAMPO} />
              </Accion>
            </div>
          )}
          {f.faltan_para_habilitar.length === 0 && !acceso.habilita && (
            <p className="mt-1 text-suave">La habilita la oficina del municipio.</p>
          )}
        </section>
      )}
    </div>
  );
}

function Papeles({ f }: { f: FichaAntenaApi }) {
  if (f.papeles.length === 0) return <Vacio>No se pide ningún papel. Se eligen en Configuración.</Vacio>;
  return (
    <ul className="divide-y divide-borde rounded-md border border-borde bg-white text-sm">
      {f.papeles.map((p) => (
        <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
          <div className="min-w-0">
            <p>
              {p.nombre}
              {!p.obligatorio && <span className="text-suave"> (opcional)</span>}
            </p>
            {p.archivo ? (
              <VistaPrevia
                href={`/antenas/archivos/${p.archivo.id}`}
                titulo={p.nombre}
                detalle={`${p.archivo.nombre}, subido el ${fechaHora(p.archivo.subido_en)} por ${p.archivo.subido_por}`}
                className="text-left text-xs break-all text-marca-700 underline"
              >
                {p.archivo.nombre}
              </VistaPrevia>
            ) : (
              <p className="text-xs text-suave">Sin adjuntar</p>
            )}
          </div>
          {f.acceso.carga && f.antena.estado !== 'baja' && (
            <Accion
              accion={subirPapel}
              ocultos={{ id: f.antena.id, documento: p.id }}
              texto={p.archivo ? 'Reemplazar' : 'Adjuntar'}
              accesible={p.nombre}
              titulo={p.nombre}
              descripcion={`PDF o foto, hasta ${f.archivo_max_mb} MB.`}
              textoConfirmar="Guardar"
            >
              <label htmlFor={`papel-${p.id}`} className="mt-3 block text-sm font-medium">
                Archivo
              </label>
              <CampoArchivo id={`papel-${p.id}`} name="archivo" accept="application/pdf,image/*" required />
            </Accion>
          )}
        </li>
      ))}
    </ul>
  );
}

function Inspecciones({ f }: { f: FichaAntenaApi }) {
  return (
    <div className="space-y-3">
      {f.acceso.inspecciona && f.antena.estado !== 'baja' && (
        <Inspeccionar id={f.antena.id} controles={f.controles} dias={f.dias_subsanar} maximoMb={f.archivo_max_mb} />
      )}
      {f.inspecciones.length === 0 ? (
        <Vacio>Todavía no se registró ninguna inspección.</Vacio>
      ) : (
        <PorPaginas
          porPagina={4}
          className="space-y-2"
          renglones={f.inspecciones.map((i) => (
            <li key={i.id} className="rounded-md border border-borde bg-white p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-medium">
                  {fechaCalendario(i.fecha)} · {i.inspector}
                </p>
                <Estado
                  marca={
                    i.conforme
                      ? { etiqueta: 'Conforme', clase: 'border-green-300 bg-green-50 text-green-900' }
                      : { etiqueta: 'Con observaciones', clase: 'border-red-300 bg-red-50 text-red-900' }
                  }
                />
              </div>
              {!i.conforme && (
                <p className="mt-1">
                  No cumple: {i.controles.filter((c) => !c.cumple).map((c) => c.texto.toLowerCase()).join(', ')}. Tiene hasta el{' '}
                  {fechaCalendario(i.subsanar_hasta)} para corregirlo.
                </p>
              )}
              {i.observaciones && <p className="mt-1 whitespace-pre-wrap text-suave">{i.observaciones}</p>}
              {i.archivos.length > 0 && (
                <div className="mt-1 flex flex-wrap gap-x-3">
                  {i.archivos.map((x) => (
                    <VistaPrevia
                      key={x.id}
                      href={`/antenas/archivos/${x.id}`}
                      titulo={`Inspección del ${fechaCalendario(i.fecha)}`}
                      detalle={x.nombre}
                      className="text-xs break-all text-marca-700 underline"
                    >
                      {x.nombre}
                    </VistaPrevia>
                  ))}
                </div>
              )}
            </li>
          ))}
        />
      )}
    </div>
  );
}

function Pagos({ f }: { f: FichaAntenaApi }) {
  const { antena: a, acceso } = f;
  const oculto = { id: a.id };
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {acceso.emite && a.estado === 'en_tramite' && !f.habilitacion_liquidada && (
          <Accion
            accion={liquidarHabilitacion}
            ocultos={oculto}
            texto="Cargar lo que paga para habilitarse"
            titulo="Lo que paga para habilitarse"
            descripcion="Se cargan la habilitación y el derecho de construcción, con los importes de la ordenanza de hoy."
            textoConfirmar="Cargar"
            variante="principal"
          />
        )}
        {acceso.emite && a.estado === 'habilitada' && !f.anual_cargada && (
          <Accion
            accion={liquidarAnual}
            ocultos={oculto}
            texto="Cargar la inspección de este año"
            titulo="Inspección anual"
            descripcion={f.aviso_anual || 'Se carga con el importe de la ordenanza de hoy.'}
            textoConfirmar="Cargar"
            variante="principal"
            soloAviso={!!f.aviso_anual}
          />
        )}
        {acceso.deuda && (
          <Accion
            accion={cargarDeuda}
            ocultos={oculto}
            texto="Cargar deuda anterior"
            titulo="Cargar deuda anterior"
            descripcion="Un año que quedó sin pagar. El interés se suma solo desde la fecha del importe."
            textoConfirmar="Cargar"
          >
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <label className="text-sm font-medium">
                Año
                <input name="anio" inputMode="numeric" maxLength={4} required placeholder="2025" className={`${CLASE_CAMPO} font-normal`} />
              </label>
              <label className="text-sm font-medium">
                Importe
                <input name="importe" inputMode="decimal" maxLength={20} required placeholder="1.500.000,00" className={`${CLASE_CAMPO} font-normal`} />
              </label>
              <div>
                <label htmlFor="deuda-al" className="text-sm font-medium">
                  Importe a la fecha
                </label>
                <CampoFecha id="deuda-al" name="al" max={hoySanJuan()} required className={CLASE_CAMPO} />
              </div>
              <label className="text-sm font-medium">
                Aclaración <span className="font-normal text-suave">(opcional)</span>
                <input name="aclaracion" maxLength={200} className={`${CLASE_CAMPO} font-normal`} />
              </label>
            </div>
          </Accion>
        )}
      </div>
      <Cargos cargos={f.cargos} acceso={acceso} />
      {acceso.planes && (
        <p className="text-sm text-suave">
          Los planes de pago se arman en{' '}
          <Link href={`/antenas/contribuyentes/${f.titular.id}`} className="text-marca-700 underline">
            la cuenta del contribuyente
          </Link>
          , con la deuda de todas sus antenas.
        </p>
      )}
    </div>
  );
}
