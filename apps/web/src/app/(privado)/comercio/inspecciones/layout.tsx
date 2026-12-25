import { accesoHabilitaciones } from '../../habilitaciones/datos';
import { Secciones } from './Secciones';

export default async function LayoutInspecciones({ children }: { children: React.ReactNode }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  return (
    <>
      <Secciones />
      <div className="mt-5">{children}</div>
    </>
  );
}
