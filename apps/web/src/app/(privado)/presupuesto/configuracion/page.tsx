import type { Metadata } from 'next';

import { CLASE_CAMPO } from '@/components/Modal';
import { llamarApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import {
  aTexto,
  type CatalogoApi,
  type Categoria,
  claseEstado,
  type CompartidaApi,
  type ItemCatalogoApi,
  porcentaje,
  type ResponsableApi,
  type SectorBreve,
} from '@/lib/presupuesto';

import { Accion } from '../Accion';
import { abrirEjercicio, cambiarPauta, guardarCompartida, guardarItem, guardarResponsable } from '../acciones';
import { accesoPresupuesto, mensajeError } from '../datos';

export const metadata: Metadata = { title: 'Configuración del presupuesto' };

const AYUDA_CATEGORIA: Record<Categoria, string> = {
  tipo: 'Clasificación general de la necesidad. Cada rubro pertenece a un tipo.',
  rubro: 'Clasificación específica. El formulario muestra solo los rubros del tipo elegido.',
  unidad: 'Cómo se cuenta lo que se pide.',
  frecuencia: 'Cuántas veces por año se repite. Multiplica la cantidad para obtener la cantidad anual.',
};

function Etiqueta({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <label htmlFor={id} className="mt-4 block text-sm font-medium">
      {children}
    </label>
  );
}

export default async function ConfiguracionPresupuesto() {
  const resultado = await accesoPresupuesto();
  if (!resultado.ok) return null;
  if (!resultado.acceso.hacienda) {
    return <p className="rounded-md border border-borde bg-white p-4 text-suave">La configuración la administra Hacienda.</p>;
  }
  const { acceso } = resultado;
  let responsables: ResponsableApi[] = [];
  let catalogo: CatalogoApi | null = null;
  let compartidas: CompartidaApi[] = [];
  let error: string | null = null;
  try {
    [responsables, catalogo, compartidas] = await Promise.all([
      llamarApi<ResponsableApi[]>('/api/v1/presupuesto/responsables'),
      llamarApi<CatalogoApi>('/api/v1/presupuesto/catalogos'),
      llamarApi<CompartidaApi[]>('/api/v1/presupuesto/compartidas'),
    ]);
  } catch (e) {
    error = mensajeError(e, 'No pudimos cargar la configuración.');
  }
  const abierto = acceso.ejercicios.find((e) => e.estado === 'preparacion');
  const nombreSector = new Map(acceso.sectores.map((s) => [s.codigo, s.nombre]));
  const proximo = (acceso.ejercicios[0]?.anio ?? new Date().getFullYear()) + 1;

  return (
    <div className="space-y-6">
      <nav aria-label="Partes de la configuración" className="flex flex-wrap gap-3 text-sm">
        <a href="#ejercicio" className="text-marca-700 underline">
          Ejercicio y pauta
        </a>
        <a href="#responsables" className="text-marca-700 underline">
          Responsables por sector
        </a>
        <a href="#catalogos" className="text-marca-700 underline">
          Listas de los formularios
        </a>
        <a href="#compartidas" className="text-marca-700 underline">
          Partidas compartidas
        </a>
      </nav>

      <section id="ejercicio" aria-labelledby="t-ejercicio" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 id="t-ejercicio" className="text-lg font-semibold">
              Ejercicio y pauta general
            </h2>
            <p className="text-sm text-suave">
              La pauta es el aumento general que se aplica al crédito vigente del año anterior para sugerir la base de cada
              partida directa. Puede haber un solo ejercicio en preparación.
            </p>
          </div>
          {!abierto && (
            <Accion
              accion={abrirEjercicio}
              ocultos={{}}
              texto="Abrir ejercicio"
              variante="principal"
              titulo="Abrir un ejercicio"
              descripcion="Los sectores van a poder cargar necesidades y revisar su proyección."
            >
              <Etiqueta id="n-anio">Año</Etiqueta>
              <input id="n-anio" name="anio" required inputMode="numeric" defaultValue={proximo} className={CLASE_CAMPO} />
              <Etiqueta id="n-pauta">Pauta general (%)</Etiqueta>
              <input id="n-pauta" name="pauta" required inputMode="decimal" placeholder="Ej.: 25 o 25,5" className={CLASE_CAMPO} />
            </Accion>
          )}
        </div>
        {acceso.ejercicios.length === 0 ? (
          <p className="mt-3 text-sm text-suave">Todavía no hay ejercicios.</p>
        ) : (
          <ul className="mt-3 divide-y divide-borde text-sm">
            {acceso.ejercicios.map((e) => (
              <li key={e.anio} className="flex flex-col gap-2 py-2 sm:flex-row sm:items-center sm:justify-between">
                <span>
                  <strong>{e.anio}</strong> <span className={claseEstado(e.estado)}>{e.estado_etiqueta}</span> · Pauta{' '}
                  {porcentaje(e.pauta_porcentaje)}
                  {e.version > 0 && ` · Versión ${e.version}`}
                  <span className="block text-xs text-suave">
                    Última modificación {fechaHora(e.actualizado_en)} por {e.actualizado_por}
                  </span>
                </span>
                {e.estado === 'preparacion' && (
                  <Accion
                    accion={cambiarPauta}
                    ocultos={{ anio: String(e.anio) }}
                    texto="Cambiar pauta"
                    titulo={`Pauta general ${e.anio}`}
                    descripcion="Cambia la base sugerida de los sectores que todavía no enviaron su proyección. Las ya enviadas conservan sus montos."
                    textoConfirmar="Guardar"
                  >
                    <Etiqueta id={`p-${e.anio}`}>Pauta general (%)</Etiqueta>
                    <input
                      id={`p-${e.anio}`}
                      name="pauta"
                      required
                      inputMode="decimal"
                      defaultValue={aTexto(e.pauta_porcentaje)}
                      className={CLASE_CAMPO}
                    />
                  </Accion>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {error || !catalogo ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : (
        <>
          <section id="responsables" aria-labelledby="t-responsables" className="rounded-lg border border-borde bg-white p-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <h2 id="t-responsables" className="text-lg font-semibold">
                  Responsables por sector
                </h2>
                <p className="text-sm text-suave">
                  Cada persona carga las necesidades y la proyección de un solo sector. Se la reconoce por el correo con el
                  que ingresa al sistema.
                </p>
              </div>
              <Accion
                accion={guardarResponsable}
                ocultos={{}}
                texto="Habilitar responsable"
                variante="principal"
                titulo="Habilitar un responsable de sector"
                textoConfirmar="Habilitar"
              >
                <CamposResponsable sectores={acceso.sectores} />
              </Accion>
            </div>
            {responsables.length === 0 ? (
              <p className="mt-3 text-sm text-suave">Todavía no hay responsables habilitados.</p>
            ) : (
              <ul className="mt-3 divide-y divide-borde text-sm">
                {responsables.map((r) => (
                  <li key={r.id} className="flex flex-col gap-2 py-2 sm:flex-row sm:items-center sm:justify-between">
                    <span className={r.activo ? '' : 'text-suave line-through'}>
                      <strong>{r.nombre}</strong> · {r.email} · {nombreSector.get(r.sector_codigo) ?? r.sector_codigo}
                      {!r.activo && ' · Dado de baja'}
                    </span>
                    <Accion
                      accion={guardarResponsable}
                      ocultos={{ id: r.id }}
                      texto="Modificar"
                      titulo={`Modificar a ${r.nombre}`}
                      textoConfirmar="Guardar"
                      accesible={r.nombre}
                    >
                      <CamposResponsable sectores={acceso.sectores} responsable={r} />
                    </Accion>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section id="catalogos" aria-labelledby="t-catalogos" className="rounded-lg border border-borde bg-white p-4">
            <h2 id="t-catalogos" className="text-lg font-semibold">
              Listas de los formularios de necesidades
            </h2>
            <p className="text-sm text-suave">
              Las necesidades guardan el valor elegido: cambiar o dar de baja un valor no modifica las ya cargadas.
            </p>
            <div className="mt-3 grid gap-4 lg:grid-cols-2">
              {(Object.keys(catalogo.categorias) as Categoria[]).map((c) => (
                <ListaCatalogo
                  key={c}
                  categoria={c}
                  titulo={catalogo.categorias[c]}
                  items={catalogo.items.filter((i) => i.categoria === c)}
                  tipos={catalogo.items.filter((i) => i.categoria === 'tipo' && i.activo)}
                />
              ))}
            </div>
          </section>

          <section id="compartidas" aria-labelledby="t-compartidas" className="rounded-lg border border-borde bg-white p-4">
            <h2 id="t-compartidas" className="text-lg font-semibold">
              Sectores de las partidas compartidas
            </h2>
            <p className="text-sm text-suave">
              Una partida compartida aparece en la proyección de los sectores marcados. Se cargaron con los seis sectores del
              Departamento Ejecutivo, como en suite-tarjeta.
            </p>
            <ul className="mt-3 divide-y divide-borde text-sm">
              {compartidas.map((x) => (
                <li key={x.codigo} className="flex flex-col gap-2 py-2 sm:flex-row sm:items-center sm:justify-between">
                  <span>
                    <span className="mr-2 font-mono text-xs">{x.codigo_formateado}</span>
                    {x.descripcion}
                    <span className="block text-xs text-suave">
                      {x.sectores.length
                        ? x.sectores.map((s) => nombreSector.get(s) ?? s).join(', ')
                        : 'Ningún sector: queda en cero'}
                    </span>
                  </span>
                  <Accion
                    accion={guardarCompartida}
                    ocultos={{ codigo: x.codigo }}
                    texto="Sectores"
                    titulo={`${x.codigo_formateado} ${x.descripcion}`}
                    textoConfirmar="Guardar"
                    accesible={`de la partida ${x.codigo_formateado}`}
                  >
                    <fieldset className="mt-4">
                      <legend className="text-sm font-medium">Sectores que la usan</legend>
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        {acceso.sectores.map((s) => (
                          <label key={s.codigo} className="flex items-center gap-2 text-sm">
                            <input type="checkbox" name="sectores" value={s.codigo} defaultChecked={x.sectores.includes(s.codigo)} />
                            {s.nombre}
                          </label>
                        ))}
                      </div>
                    </fieldset>
                  </Accion>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}

function CamposResponsable({ sectores, responsable }: { sectores: SectorBreve[]; responsable?: ResponsableApi }) {
  const s = responsable?.id ?? 'nuevo';
  return (
    <>
      {!responsable && (
        <>
          <Etiqueta id={`r-email-${s}`}>Correo con el que ingresa</Etiqueta>
          <input id={`r-email-${s}`} name="email" type="email" required maxLength={254} className={CLASE_CAMPO} />
        </>
      )}
      <Etiqueta id={`r-nombre-${s}`}>Nombre y apellido</Etiqueta>
      <input
        id={`r-nombre-${s}`}
        name="nombre"
        required
        minLength={3}
        maxLength={160}
        defaultValue={responsable?.nombre}
        className={CLASE_CAMPO}
      />
      <Etiqueta id={`r-sector-${s}`}>Sector</Etiqueta>
      <select
        id={`r-sector-${s}`}
        name="sector_codigo"
        required
        defaultValue={responsable?.sector_codigo ?? ''}
        className={CLASE_CAMPO}
      >
        <option value="">Elegí el sector</option>
        {sectores.map((x) => (
          <option key={x.codigo} value={x.codigo}>
            {x.nombre}
          </option>
        ))}
      </select>
      {responsable && (
        <label className="mt-4 flex items-center gap-2 text-sm">
          <input type="checkbox" name="activo" defaultChecked={responsable.activo} />
          Habilitado (desmarcar para darlo de baja)
        </label>
      )}
    </>
  );
}

function CamposItem({ categoria, item, tipos }: { categoria: Categoria; item?: ItemCatalogoApi; tipos: ItemCatalogoApi[] }) {
  const s = item?.id ?? `nuevo-${categoria}`;
  return (
    <>
      <input type="hidden" name="categoria" value={categoria} />
      <Etiqueta id={`i-valor-${s}`}>Nombre</Etiqueta>
      <input
        id={`i-valor-${s}`}
        name="valor"
        required
        minLength={2}
        maxLength={120}
        defaultValue={item?.valor}
        className={CLASE_CAMPO}
      />
      {categoria === 'rubro' && (
        <>
          <Etiqueta id={`i-tipo-${s}`}>Tipo de necesidad al que pertenece</Etiqueta>
          <select id={`i-tipo-${s}`} name="tipo_padre" required defaultValue={item?.tipo_padre ?? ''} className={CLASE_CAMPO}>
            <option value="">Elegí el tipo</option>
            {tipos.map((t) => (
              <option key={t.id} value={t.valor}>
                {t.valor}
              </option>
            ))}
          </select>
        </>
      )}
      {categoria === 'frecuencia' && (
        <>
          <Etiqueta id={`i-mult-${s}`}>Veces por año</Etiqueta>
          <input
            id={`i-mult-${s}`}
            name="multiplicador"
            required
            inputMode="decimal"
            defaultValue={item?.multiplicador ? String(Number(item.multiplicador)) : ''}
            className={CLASE_CAMPO}
          />
        </>
      )}
      {item && (
        <label className="mt-4 flex items-center gap-2 text-sm">
          <input type="checkbox" name="activo" defaultChecked={item.activo} />
          En uso (desmarcar para que no se ofrezca más)
        </label>
      )}
    </>
  );
}

function ListaCatalogo({
  categoria,
  titulo,
  items,
  tipos,
}: {
  categoria: Categoria;
  titulo: string;
  items: ItemCatalogoApi[];
  tipos: ItemCatalogoApi[];
}) {
  return (
    <div className="rounded-md border border-borde p-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="font-medium">{titulo}</h3>
          <p className="text-xs text-suave">{AYUDA_CATEGORIA[categoria]}</p>
        </div>
        <Accion
          accion={guardarItem}
          ocultos={{}}
          texto="Agregar"
          titulo={`Agregar a ${titulo.toLowerCase()}`}
          accesible={`a ${titulo.toLowerCase()}`}
        >
          <CamposItem categoria={categoria} tipos={tipos} />
        </Accion>
      </div>
      <ul className="mt-2 divide-y divide-borde text-sm">
        {items.map((i) => (
          <li key={i.id} className="flex items-center justify-between gap-2 py-1.5">
            <span className={i.activo ? '' : 'text-suave line-through'}>
              {i.valor}
              {i.tipo_padre && <span className="text-xs text-suave"> · {i.tipo_padre}</span>}
              {i.multiplicador && <span className="text-xs text-suave"> · {Number(i.multiplicador)} por año</span>}
            </span>
            <Accion
              accion={guardarItem}
              ocultos={{ id: i.id }}
              texto="Modificar"
              titulo={`Modificar «${i.valor}»`}
              textoConfirmar="Guardar"
              accesible={i.valor}
            >
              <CamposItem categoria={categoria} item={i} tipos={tipos} />
            </Accion>
          </li>
        ))}
      </ul>
    </div>
  );
}
