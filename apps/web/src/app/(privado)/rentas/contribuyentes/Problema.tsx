export function Problema({ mensaje }: { mensaje: string }) {
  return (
    <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
      {mensaje}
    </p>
  );
}

export const NO_EDITA = 'Tu oficina no puede cambiar estos datos.';
