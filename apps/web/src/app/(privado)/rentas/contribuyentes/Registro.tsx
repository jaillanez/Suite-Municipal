import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import { SelectorArchivos } from '@/components/SelectorArchivos';
import { tamanoLegible } from '@/lib/expedientes';
import { fechaCalendario, fechaHora, hoySanJuan } from '@/lib/fechas';
import type { CambioRentasApi, DocumentoRentasApi } from '@/lib/rentas';

import { Accion } from '../../presupuesto/Accion';
import { darDeBaja, quitarDocumento, reactivar, subirDocumentos } from '../acciones';
import { Vacio } from './Listas';
import { VerDocumento } from './VerDocumento';

/** De quién es: viaja en cada formulario. */
export interface Duenio extends Record<string, string> {
  que: 'persona' | 'inmueble' | 'comercio';
  cual: string;
}

const LISTA = 'divide-y divide-borde text-sm';
const TIPOS =
  '.pdf,.jpg,.jpeg,.png,.webp,.xls,.xlsx,.doc,.docx,application/pdf,image/jpeg,image/png,image/webp';

export function Documentacion({
  duenio,
  documentos,
  edita,
  papeles = [],
}: {
  duenio: Duenio;
  documentos: DocumentoRentasApi[];
  edita: boolean;
  /** Los que suelen pedirse, para elegir el nombre. */
  papeles?: string[];
}) {
  return (
    <div className="space-y-4">
      {edita && (
        <Accion
          accion={subirDocumentos}
          ocultos={duenio}
          texto="Subir documentos"
          titulo="Subir documentos"
          textoConfirmar="Subir"
          variante="principal"
        >
          <label htmlFor="d-descripcion" className="mt-4 block text-sm font-medium">
            Qué es
          </label>
          <input
            id="d-descripcion"
            name="descripcion"
            required
            minLength={2}
            maxLength={120}
            autoComplete="off"
            placeholder="Escritura, DNI, plano…"
            list="d-papeles"
            className={CLASE_CAMPO}
          />
          <datalist id="d-papeles">
            {papeles.map((p) => (
              <option key={p} value={p} />
            ))}
          </datalist>
          <p className="mt-4 text-sm font-medium">Archivos</p>
          <SelectorArchivos
            id="d-archivos"
            nombre="archivos"
            aceptar={TIPOS}
            ayuda="PDF, fotos, Excel o Word, de hasta 10 MB cada uno."
          />
        </Accion>
      )}
      {documentos.length === 0 ? (
        <Vacio>No hay documentos.</Vacio>
      ) : (
        <ul className={LISTA}>
          {documentos.map((d) => (
            <li key={d.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
              <div className="min-w-0">
                <VerDocumento documento={d} />
                <p className="break-words text-suave">
                  {d.nombre_archivo} · {tamanoLegible(d.tamano)}
                </p>
                <p className="text-xs text-suave">
                  Lo subió {d.subido_por} el {fechaHora(d.subido_en)}
                </p>
              </div>
              {edita && (
                <Accion
                  accion={quitarDocumento}
                  ocultos={{ documento: d.id }}
                  texto="Quitar"
                  accesible={d.descripcion}
                  titulo="Quitar el documento"
                  descripcion={`«${d.descripcion}» deja de verse en la ficha.`}
                  textoConfirmar="Quitar"
                />
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Cambios({ cambios }: { cambios: CambioRentasApi[] }) {
  if (cambios.length === 0) return <Vacio>Todavía no se cargó ni cambió nada.</Vacio>;
  return (
    <ol className={LISTA}>
      {cambios.map((c, n) => (
        <li key={n} className="py-3 first:pt-0 last:pb-0">
          <p>
            <span className="font-medium">{c.que}</span>{' '}
            <span className="text-suave">
              {c.por}, {fechaHora(c.en)}
            </span>
          </p>
          <ul className="mt-1 break-words text-suave">
            {Object.entries(c.campos).map(([campo, [antes, despues]]) => (
              <li key={campo}>
                {campo}: {antes ? `«${antes}» pasó a ${despues ? `«${despues}»` : 'vacío'}` : despues}
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  );
}

/** «Dar de baja» con fecha y motivo, o «Volver a dar de alta». */
export function Baja({ duenio, nombre, bajaEl }: { duenio: Duenio; nombre: string; bajaEl: string | null }) {
  if (bajaEl) {
    return (
      <Accion
        accion={reactivar}
        ocultos={duenio}
        texto="Volver a dar de alta"
        titulo="Volver a dar de alta"
        descripcion={`${nombre} queda activo otra vez. La baja anterior sigue en Cambios.`}
        textoConfirmar="Dar de alta"
      />
    );
  }
  return (
    <Accion
      accion={darDeBaja}
      ocultos={duenio}
      texto="Dar de baja"
      titulo={`Dar de baja: ${nombre}`}
      descripcion="No se borra nada: conserva su historial y se puede volver a dar de alta."
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Dar de baja"
      variante="peligro"
    >
      <label htmlFor="b-desde" className="mt-4 block text-sm font-medium">
        Desde
      </label>
      <CampoFecha id="b-desde" name="desde" defaultValue={hoySanJuan()} max={hoySanJuan()} required className={CLASE_CAMPO} />
    </Accion>
  );
}

export function DadoDeBaja({ el, motivo }: { el: string | null; motivo: string }) {
  if (!el) return null;
  return (
    <p className="mt-2 text-sm font-medium text-error">
      De baja desde el {fechaCalendario(el)}: {motivo}
    </p>
  );
}

/** Los datos cargados, solo los que tienen algo. */
export function Datos({ datos }: { datos: [string, React.ReactNode][] }) {
  return (
    <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
      {datos.map(
        ([etiqueta, valor]) =>
          valor && (
            <div key={etiqueta} className="min-w-0">
              <dt className="text-suave">{etiqueta}</dt>
              <dd className="break-words whitespace-pre-line">{valor}</dd>
            </div>
          ),
      )}
    </dl>
  );
}

/** Todos los datos cargados, por grupo; los grupos vacíos no se muestran. */
export function DatosPorGrupo({ grupos }: { grupos: [string, [string, React.ReactNode][]][] }) {
  const conAlgo = grupos.filter(([, datos]) => datos.some(([, valor]) => valor));
  if (conAlgo.length === 0) return <Vacio>Todavía no se cargó ningún dato.</Vacio>;
  return (
    <div className="divide-y divide-borde">
      {conAlgo.map(([titulo, datos]) => (
        <div key={titulo} className="py-4 first:pt-0 last:pb-0">
          <h3 className="font-semibold">{titulo}</h3>
          <Datos datos={datos} />
        </div>
      ))}
    </div>
  );
}

export function Falta({ falta }: { falta: string[] }) {
  if (falta.length === 0) return null;
  return (
    <p className="mt-3 text-sm">
      <span className="font-medium">Falta completar:</span> {falta.join(', ').toLowerCase().replace(/\b(iva|cuit)\b/g, (s) => s.toUpperCase())}
    </p>
  );
}

export const siNo = (valor: boolean | null | undefined) => (valor == null ? '' : valor ? 'Sí' : 'No');
export const fecha = (valor: string | null | undefined) => (valor ? fechaCalendario(valor) : '');
export const metros = (valor: string | null | undefined) =>
  valor ? `${Number(valor).toLocaleString('es-AR')} m²` : '';
