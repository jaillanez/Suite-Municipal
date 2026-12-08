import type { Metadata } from 'next';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaHora } from '@/lib/fechas';
import type { ConfigFlotaApi, ItemCatalogoApi } from '@/lib/flota';

import { Accion } from '../../presupuesto/Accion';
import { borrarItem, guardarConfiguracion, guardarItem } from '../acciones';
import { accesoFlota, leer } from '../datos';

export const metadata: Metadata = { title: 'Configuración · Flota' };

const ETIQUETA = 'mt-4 block text-sm font-medium';
const SECCION = 'rounded-lg border border-borde bg-white p-4';

/** Tipos de fábrica que no se pueden borrar (el backend también lo impide). */
const PROTEGIDOS = new Set(['OTRO', 'LIVIANO']);

type Clase = 'sedes' | 'areas' | 'tipos';
const LISTAS: { clase: Clase; titulo: string; singular: string; sigla: number; ejemplo: string; ayuda: string }[] = [
  {
    clase: 'sedes',
    titulo: 'Sedes',
    singular: 'sede',
    sigla: 3,
    ejemplo: 'Corralón municipal',
    ayuda: 'Lugar donde se guarda la unidad. La sigla va en el código interno (FL-COR-…).',
  },
  {
    clase: 'tipos',
    titulo: 'Tipos de unidad',
    singular: 'tipo',
    sigla: 2,
    ejemplo: 'Camioneta',
    ayuda: 'La sigla va en el código interno (FL-…-CA-001). «Otro» y «Liviano» no se pueden borrar.',
  },
  { clase: 'areas', titulo: 'Áreas', singular: 'área', sigla: 0, ejemplo: 'Obras y Servicios', ayuda: 'Área del municipio que usa la unidad.' },
];

export default async function ConfiguracionFlota() {
  const acceso = await accesoFlota();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { opera, configura } = acceso.datos;
  const [config, listas] = await Promise.all([
    leer<ConfigFlotaApi>('/api/v1/flota/configuracion', 'No pudimos cargar la configuración.'),
    Promise.all(
      LISTAS.map((l) => leer<ItemCatalogoApi[]>(`/api/v1/flota/configuracion/${l.clase}`, 'No pudimos cargar la lista.')),
    ),
  ]);
  if (!config.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {config.mensaje}
      </p>
    );
  }
  const c = config.datos;
  const nombreOficina = (codigo: string) => (c.oficinas[codigo] ? `${c.oficinas[codigo]} (${codigo})` : codigo);

  return (
    <div className="space-y-5">
      {!opera && (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          Tu oficina consulta Flota: ves la configuración pero no la podés cambiar.
        </p>
      )}

      <section className={SECCION} aria-labelledby="t-general">
        <h2 id="t-general" className="font-semibold">
          Oficinas, avisos y documentos
        </h2>
        <p className="mt-1 text-xs text-suave">
          Último cambio: {fechaHora(c.actualizado_en)}
          {c.actualizado_por && ` (${c.actualizado_por})`}
        </p>
        <FormularioGeneral c={c} opera={opera} configura={configura} nombreOficina={nombreOficina} />
      </section>

      {LISTAS.map((l, i) => {
        const items = listas[i]!;
        return (
          <section key={l.clase} className={SECCION} aria-labelledby={`t-${l.clase}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 id={`t-${l.clase}`} className="font-semibold">
                  {l.titulo}
                </h2>
                <p className="text-xs text-suave">{l.ayuda}</p>
              </div>
              {opera && (
                <Accion
                  accion={guardarItem}
                  ocultos={{ clase: l.clase, item: '' }}
                  texto={`Agregar ${l.singular}`}
                  titulo={`Agregar ${l.singular}`}
                  variante="principal"
                  textoConfirmar="Agregar"
                >
                  <CamposItem clase={l.clase} lista={l} />
                </Accion>
              )}
            </div>
            {!items.ok ? (
              <p role="alert" className="mt-3 text-sm text-error">
                {items.mensaje}
              </p>
            ) : items.datos.length === 0 ? (
              <p className="mt-3 text-sm text-suave">Todavía no hay {l.titulo.toLowerCase()} cargadas.</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-suave">
                    <tr>
                      <th className="py-1 pr-3 font-medium">Nombre</th>
                      {l.sigla > 0 && <th className="py-1 pr-3 font-medium">Sigla</th>}
                      <th className="py-1 pr-3 font-medium">Unidades</th>
                      <th className="py-1 pr-3 font-medium">Estado</th>
                      {opera && (
                        <th className="py-1 font-medium">
                          <span className="sr-only">Acciones</span>
                        </th>
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {items.datos.map((it) => (
                      <tr key={it.id} className="border-t border-borde">
                        <td className="py-2 pr-3">{it.nombre}</td>
                        {l.sigla > 0 && <td className="py-2 pr-3 font-mono">{it.sigla}</td>}
                        <td className="py-2 pr-3">{it.unidades}</td>
                        <td className="py-2 pr-3">{it.activo ? 'Activa' : 'Inactiva'}</td>
                        {opera && (
                          <td className="py-2">
                            <div className="flex flex-wrap justify-end gap-2">
                              <Accion
                                accion={guardarItem}
                                ocultos={{ clase: l.clase, item: it.id }}
                                texto="Modificar"
                                titulo={`Modificar ${l.singular}`}
                                accesible={it.nombre}
                                textoConfirmar="Guardar"
                              >
                                <CamposItem clase={l.clase} lista={l} item={it} />
                              </Accion>
                              {it.unidades === 0 && !(l.clase === 'tipos' && PROTEGIDOS.has(it.codigo)) && (
                                <Accion
                                  accion={borrarItem}
                                  ocultos={{ clase: l.clase, item: it.id }}
                                  texto="Borrar"
                                  titulo={`Borrar «${it.nombre}»`}
                                  descripcion="Se quita de la lista. Ninguna unidad la usa."
                                  accesible={it.nombre}
                                  variante="peligro"
                                  textoConfirmar="Borrar"
                                />
                              )}
                            </div>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}

function CamposItem({ clase, lista, item }: { clase: Clase; lista: (typeof LISTAS)[number]; item?: ItemCatalogoApi }) {
  const p = `${clase}-${item?.id ?? 'nuevo'}`;
  return (
    <>
      <label htmlFor={`${p}-nombre`} className={ETIQUETA}>
        Nombre
      </label>
      <input
        id={`${p}-nombre`}
        name="nombre"
        required
        maxLength={120}
        defaultValue={item?.nombre ?? ''}
        placeholder={`Ej.: ${lista.ejemplo}`}
        className={CLASE_CAMPO}
      />
      {lista.sigla > 0 && (
        <>
          <label htmlFor={`${p}-sigla`} className={ETIQUETA}>
            Sigla ({lista.sigla} letras o números){' '}
            {!item && <span className="font-normal text-suave">(si la dejás vacía, se sugiere sola)</span>}
          </label>
          <input
            id={`${p}-sigla`}
            name="sigla"
            maxLength={lista.sigla}
            defaultValue={item?.sigla ?? ''}
            placeholder={lista.sigla === 3 ? 'Ej.: COR' : 'Ej.: CT'}
            className={`${CLASE_CAMPO} uppercase`}
          />
        </>
      )}
      <label htmlFor={`${p}-orden`} className={ETIQUETA}>
        Orden en las listas
      </label>
      <input
        id={`${p}-orden`}
        name="orden"
        type="number"
        min={0}
        max={9999}
        defaultValue={item?.orden ?? 0}
        className={CLASE_CAMPO}
      />
      <label className="mt-4 flex items-center gap-2 text-sm">
        <input type="checkbox" name="activo" defaultChecked={item?.activo ?? true} />
        Activa (aparece para elegir en las unidades)
      </label>
    </>
  );
}

function FormularioGeneral({
  c,
  opera,
  configura,
  nombreOficina,
}: {
  c: ConfigFlotaApi;
  opera: boolean;
  configura: boolean;
  nombreOficina: (codigo: string) => string;
}) {
  const documentos = Object.entries(c.documentos);
  const oficinas = Object.entries(c.oficinas);
  const lectura = !opera;
  const contenido = (
    <>
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Oficinas</legend>
        {configura ? (
          <>
            <label htmlFor="c-oficina" className="mt-2 block text-sm">
              Oficina de Flota (carga y opera)
            </label>
            <select id="c-oficina" name="oficina_flota" defaultValue={c.oficina_flota} className={CLASE_CAMPO}>
              <option value="">Ninguna (solo administradores)</option>
              {oficinas.map(([codigo, nombre]) => (
                <option key={codigo} value={codigo}>
                  {nombre} ({codigo})
                </option>
              ))}
            </select>
            <p className="mt-3 text-sm">Oficinas que solo consultan</p>
            <div className="mt-1 grid gap-1 sm:grid-cols-2">
              {oficinas.map(([codigo, nombre]) => (
                <label key={codigo} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    name="oficinas_consulta"
                    value={codigo}
                    defaultChecked={c.oficinas_consulta.includes(codigo)}
                  />
                  {nombre} ({codigo})
                </label>
              ))}
            </div>
          </>
        ) : (
          <>
            <input type="hidden" name="oficina_flota" value={c.oficina_flota} />
            {c.oficinas_consulta.map((o) => (
              <input key={o} type="hidden" name="oficinas_consulta" value={o} />
            ))}
            <p className="mt-2 text-sm">
              Oficina de Flota: {c.oficina_flota ? nombreOficina(c.oficina_flota) : 'ninguna (solo administradores)'}
            </p>
            <p className="mt-1 text-sm">
              Solo consultan: {c.oficinas_consulta.length ? c.oficinas_consulta.map(nombreOficina).join(', ') : 'ninguna'}
            </p>
            <p className="mt-1 text-xs text-suave">Las oficinas las elige un administrador.</p>
          </>
        )}
      </fieldset>

      <fieldset className="mt-5">
        <legend className="text-sm font-medium">Documentos</legend>
        <p className="text-xs text-suave">
          Días antes del vencimiento en que el documento pasa a «por vencer». Si un documento marcado como crítico está
          vencido o falta, la unidad figura como «no debe salir».
        </p>
        <div className="mt-2 overflow-x-auto">
          <table className="text-sm">
            <thead className="text-left text-suave">
              <tr>
                <th className="py-1 pr-4 font-medium">Documento</th>
                <th className="py-1 pr-4 font-medium">Días de aviso</th>
                <th className="py-1 font-medium">Crítico</th>
              </tr>
            </thead>
            <tbody>
              {documentos.map(([tipo, nombre]) => (
                <tr key={tipo} className="border-t border-borde">
                  <td className="py-2 pr-4">{nombre}</td>
                  <td className="py-2 pr-4">
                    <input
                      name={`dias_${tipo}`}
                      type="number"
                      min={0}
                      max={365}
                      required
                      aria-label={`Días de aviso para ${nombre}`}
                      defaultValue={c.dias_aviso[tipo] ?? 30}
                      disabled={lectura}
                      className="w-24 rounded-md border border-borde px-2 py-1"
                    />
                  </td>
                  <td className="py-2">
                    <input
                      type="checkbox"
                      name="criticos"
                      value={tipo}
                      aria-label={`${nombre} es crítico`}
                      defaultChecked={c.criticos.includes(tipo)}
                      disabled={lectura}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </fieldset>

      <fieldset className="mt-5">
        <legend className="text-sm font-medium">Póliza del seguro</legend>
        <label className="mt-2 flex items-start gap-2 text-sm">
          <input type="checkbox" name="fuente_seguro" defaultChecked={c.fuente_seguro} disabled={lectura} className="mt-1" />
          <span>
            Usar la póliza importada para completar datos vacíos de las unidades (marca, modelo, año, motor, chasis).
            Nunca reemplaza lo que se confirmó a mano.
          </span>
        </label>
        <p className="mt-1 text-xs text-suave">
          Vehículos en la última póliza importada: {c.items_poliza}. Se carga desde «Importar planillas».
        </p>
      </fieldset>

      <label htmlFor="c-tel" className={ETIQUETA}>
        Teléfono de contacto de Flota <span className="font-normal text-suave">(aparece al escanear el QR)</span>
      </label>
      <input
        id="c-tel"
        name="telefono_contacto"
        maxLength={40}
        defaultValue={c.telefono_contacto}
        placeholder="Ej.: 264 555 1234"
        disabled={lectura}
        className={CLASE_CAMPO}
      />
    </>
  );

  if (lectura) return <div>{contenido}</div>;
  return (
    <div className="mt-4">
      <Accion
        accion={guardarConfiguracion}
        ocultos={{}}
        texto="Modificar configuración"
        titulo="Configuración de Flota"
        variante="principal"
        textoConfirmar="Guardar"
        ancho="44rem"
      >
        {contenido}
      </Accion>
      <div className="mt-4 text-sm">
        <p>Oficina de Flota: {c.oficina_flota ? nombreOficina(c.oficina_flota) : 'ninguna (solo administradores)'}</p>
        <p className="mt-1">
          Solo consultan: {c.oficinas_consulta.length ? c.oficinas_consulta.map(nombreOficina).join(', ') : 'ninguna'}
        </p>
        <p className="mt-1">
          Críticos: {c.criticos.length ? c.criticos.map((t) => c.documentos[t] ?? t).join(', ') : 'ninguno'} · Aviso:{' '}
          {documentos.map(([t, n]) => `${n} ${c.dias_aviso[t] ?? 30} días`).join(', ')}
        </p>
        <p className="mt-1">
          Completar con la póliza: {c.fuente_seguro ? 'sí' : 'no'} · Teléfono de contacto: {c.telefono_contacto || 'sin cargar'}
        </p>
      </div>
    </div>
  );
}
