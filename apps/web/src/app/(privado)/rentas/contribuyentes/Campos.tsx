import { CLASE_CAMPO } from '@/components/Modal';

/** Un campo con su etiqueta. Solo los obligatorios llevan marca: son pocos. */
export function Campo({
  id,
  etiqueta,
  obligatorio = false,
  ancho = false,
  ayuda,
  children,
}: {
  id: string;
  etiqueta: string;
  obligatorio?: boolean;
  /** Ocupa todo el renglón. */
  ancho?: boolean;
  ayuda?: string;
  children: React.ReactNode;
}) {
  return (
    <div className={ancho ? 'sm:col-span-full' : ''}>
      <label htmlFor={id} className="text-sm font-medium">
        {etiqueta}
        {obligatorio && <span className="font-normal text-suave"> (obligatorio)</span>}
      </label>
      {children}
      {ayuda && <p className="mt-1 text-xs text-suave">{ayuda}</p>}
    </div>
  );
}

export function Texto({
  id,
  name,
  etiqueta,
  valor = '',
  maximo,
  obligatorio = false,
  ancho = false,
  tipo = 'text',
  modo,
  entero = false,
  lista,
  ayuda,
}: {
  id: string;
  name: string;
  etiqueta: string;
  valor?: string;
  maximo: number;
  obligatorio?: boolean;
  ancho?: boolean;
  tipo?: 'text' | 'email' | 'tel';
  modo?: 'numeric' | 'decimal';
  /** Una cantidad, sin decimales. */
  entero?: boolean;
  /** Para elegir; también se puede escribir otra cosa. */
  lista?: string[];
  ayuda?: string;
}) {
  return (
    <Campo id={id} etiqueta={etiqueta} obligatorio={obligatorio} ancho={ancho} ayuda={ayuda}>
      <input
        id={id}
        name={name}
        type={tipo}
        inputMode={entero ? 'numeric' : modo}
        pattern={entero ? '[0-9]*' : undefined}
        title={entero ? 'Solo números, sin puntos ni comas.' : undefined}
        defaultValue={valor}
        required={obligatorio}
        maxLength={maximo}
        autoComplete="off"
        list={lista?.length ? `${id}-lista` : undefined}
        className={CLASE_CAMPO}
      />
      {!!lista?.length && (
        <datalist id={`${id}-lista`}>
          {lista.map((o) => (
            <option key={o} value={o} />
          ))}
        </datalist>
      )}
    </Campo>
  );
}

/** Una lista para elegir. Con `alCambiar`, el valor lo maneja quien la usa. */
export function Opciones({
  id,
  name,
  etiqueta,
  opciones,
  valor,
  vacio = 'Sin definir',
  alCambiar,
  ancho,
  ayuda,
}: {
  id: string;
  name: string;
  etiqueta: string;
  opciones: Record<string, string>;
  valor: string;
  /** null: siempre hay una elegida. */
  vacio?: string | null;
  alCambiar?: (valor: string) => void;
  ancho?: boolean;
  ayuda?: string;
}) {
  return (
    <Campo id={id} etiqueta={etiqueta} ancho={ancho} ayuda={ayuda}>
      <select
        id={id}
        name={name}
        {...(alCambiar ? { value: valor, onChange: (e) => alCambiar(e.target.value) } : { defaultValue: valor })}
        className={CLASE_CAMPO}
      >
        {vacio !== null && <option value="">{vacio}</option>}
        {Object.entries(opciones).map(([clave, texto]) => (
          <option key={clave} value={clave}>
            {texto}
          </option>
        ))}
      </select>
    </Campo>
  );
}

export function Marca({
  name,
  marcada,
  alCambiar,
  children,
}: {
  name: string;
  marcada: boolean;
  alCambiar?: (marcada: boolean) => void;
  children: React.ReactNode;
}) {
  return (
    <label className="flex items-center gap-2 self-end pb-2 text-sm">
      <input
        type="checkbox"
        name={name}
        {...(alCambiar ? { checked: marcada, onChange: (e) => alCambiar(e.target.checked) } : { defaultChecked: marcada })}
      />
      {children}
    </label>
  );
}

export function Observaciones({ id, valor = '' }: { id: string; valor?: string }) {
  return (
    <Campo id={id} etiqueta="Observaciones" ancho>
      <textarea id={id} name="observaciones" defaultValue={valor} maxLength={1000} rows={3} className={CLASE_CAMPO} />
    </Campo>
  );
}

/** Un grupo de campos del formulario, con su título. */
export function Grupo({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <fieldset className="rounded-lg border border-borde bg-white p-4 pt-3">
      <legend className="contents">
        <span className="block font-semibold">{titulo}</span>
      </legend>
      <div className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{children}</div>
    </fieldset>
  );
}

/** «250.50» de la API a «250,50». */
export const conComa = (numero: string | null | undefined) => numero?.replace('.', ',') ?? '';
