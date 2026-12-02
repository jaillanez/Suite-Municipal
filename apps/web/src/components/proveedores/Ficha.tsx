import type { ArchivoProveedorApi, DatosProveedorApi, EstadoProveedor, RubroApi } from '@/lib/api';
import { fechaCalendario, fechaHora } from '@/lib/fechas';

const COLOR_ESTADO: Record<EstadoProveedor, string> = {
  presentada: 'bg-marca-50 text-marca-700',
  observada: 'bg-amber-50 text-amber-800',
  inscripto: 'bg-green-50 text-exito',
  rechazada: 'bg-red-50 text-error',
  suspendido: 'bg-red-50 text-error',
};

export function EstadoProveedorEtiqueta({ estado, etiqueta }: { estado: EstadoProveedor; etiqueta: string }) {
  return <span className={`inline-block rounded px-2 py-0.5 text-sm font-medium ${COLOR_ESTADO[estado]}`}>{etiqueta}</span>;
}

function Dato({ titulo, valor }: { titulo: string; valor: string }) {
  return (
    <div>
      <dt className="text-sm text-suave">{titulo}</dt>
      <dd className="break-words">{valor || '—'}</dd>
    </div>
  );
}

export function DatosProveedor({ datos, rubros }: { datos: DatosProveedorApi; rubros: RubroApi[] }) {
  return (
    <section aria-labelledby="t-datos" className="mt-6 rounded-lg border border-borde bg-white">
      <h2 id="t-datos" className="border-b border-borde px-4 py-3 font-semibold">
        Datos del proveedor
      </h2>
      <dl className="grid gap-4 p-4 sm:grid-cols-2">
        <Dato titulo="CUIT" valor={datos.cuit_formateado} />
        <Dato titulo="Tipo de persona" valor={datos.tipo_persona === 'juridica' ? 'Persona jurídica' : 'Persona humana'} />
        <Dato titulo="Razón social o nombre" valor={datos.razon_social} />
        <Dato titulo="Nombre de fantasía" valor={datos.nombre_fantasia} />
        <Dato
          titulo="Domicilio fiscal"
          valor={`${datos.domicilio_fiscal}, ${datos.localidad}, ${datos.provincia} (${datos.codigo_postal})`}
        />
        <Dato titulo="Teléfono" valor={datos.telefono} />
        <Dato titulo="Correo" valor={datos.email} />
        <Dato titulo="Condición frente al IVA" valor={datos.condicion_iva_etiqueta} />
        <Dato titulo="Ingresos Brutos" valor={datos.ingresos_brutos} />
        <Dato titulo="Rubros" valor={rubros.map((r) => r.nombre).join(', ')} />
      </dl>
    </section>
  );
}

function tamano(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1).replace('.', ',')} MB` : `${Math.ceil(bytes / 1024)} KB`;
}

export function ListaArchivos({
  archivos,
  enlace,
}: {
  archivos: ArchivoProveedorApi[];
  /** Si se indica, cada archivo se puede abrir (solo en el área privada). */
  enlace?: (a: ArchivoProveedorApi) => string;
}) {
  if (archivos.length === 0) return <p className="px-4 py-4 text-suave">No hay papeles presentados.</p>;
  return (
    <ul className="divide-y divide-borde">
      {archivos.map((a) => (
        <li key={a.id} className="px-4 py-3">
          <p className="font-medium">{a.documento || 'Papel que ya no se pide'}</p>
          <p className="text-sm">
            {enlace ? (
              <a href={enlace(a)} target="_blank" rel="noopener" className="text-marca-700 underline">
                {a.nombre_archivo}
              </a>
            ) : (
              a.nombre_archivo
            )}{' '}
            <span className="text-suave">({tamano(a.tamano)})</span>
          </p>
          <p className="text-xs text-suave">
            Presentado el {fechaHora(a.subido_en)}
            {a.vencimiento ? ` · Vence el ${fechaCalendario(a.vencimiento)}` : ''}
          </p>
        </li>
      ))}
    </ul>
  );
}
