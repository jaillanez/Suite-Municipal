import { CLASE_CAMPO } from '@/components/Modal';

/** Un campo con su etiqueta. Los que no llevan «opcional» son obligatorios. */
export function Campo({
  id,
  etiqueta,
  opcional = false,
  ancho = false,
  children,
}: {
  id: string;
  etiqueta: string;
  opcional?: boolean;
  /** Ocupa las dos columnas. */
  ancho?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className={ancho ? 'sm:col-span-2' : ''}>
      <label htmlFor={id} className="text-sm font-medium">
        {etiqueta}
        {opcional && <span className="font-normal text-suave"> (opcional)</span>}
      </label>
      {children}
    </div>
  );
}

export function Texto({
  id,
  name,
  etiqueta,
  valor = '',
  maximo,
  opcional = false,
  ancho = false,
  tipo = 'text',
  modo,
}: {
  id: string;
  name: string;
  etiqueta: string;
  valor?: string;
  maximo: number;
  opcional?: boolean;
  ancho?: boolean;
  tipo?: 'text' | 'email' | 'tel';
  modo?: 'numeric' | 'decimal';
}) {
  return (
    <Campo id={id} etiqueta={etiqueta} opcional={opcional} ancho={ancho}>
      <input
        id={id}
        name={name}
        type={tipo}
        inputMode={modo}
        defaultValue={valor}
        required={!opcional}
        maxLength={maximo}
        autoComplete="off"
        className={CLASE_CAMPO}
      />
    </Campo>
  );
}

export function Observaciones({ id, valor = '' }: { id: string; valor?: string }) {
  return (
    <Campo id={id} etiqueta="Observaciones" opcional ancho>
      <textarea id={id} name="observaciones" defaultValue={valor} maxLength={1000} rows={2} className={CLASE_CAMPO} />
    </Campo>
  );
}

export const REJILLA = 'mt-4 grid gap-4 sm:grid-cols-2';
