import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_SECUNDARIO } from '@/lib/clases';
import { ESTADOS_BANDEJA } from '@/lib/declaraciones';
import { fechaCalendario, hoySanJuan } from '@/lib/fechas';

import { buscarDeclaraciones } from './acciones';
import { Bandeja } from './Bandeja';
import { CargaEnPapel } from './CargaEnPapel';
import { inicioDdjj } from './datos';
import { porInternet } from './porInternet';

export const metadata: Metadata = { title: 'DDJJ · Comercio' };

type Consulta = { anio?: string; estado?: string; pagina?: string };

export default async function PaginaDdjj({ searchParams }: { searchParams: Promise<Consulta> }) {
  const [consulta, inicio] = await Promise.all([searchParams, inicioDdjj()]);
  if (!inicio.ok) return <Aviso mensaje={inicio.mensaje} />;
  const { ejercicios } = inicio.datos;
  const ejercicio = ejercicios.find((e) => String(e.anio) === consulta.anio) ?? ejercicios[0];
  if (!ejercicio) return <Aviso mensaje="No hay ningún año cargado." />;
  const filtros = {
    anio: ejercicio.anio,
    estado: ESTADOS_BANDEJA.some((e) => e.valor === consulta.estado) ? consulta.estado! : '',
    q: '',
    pagina: /^[1-9]\d{0,4}$/.test(consulta.pagina ?? '') ? Number(consulta.pagina) : 1,
  };
  const bandeja = await buscarDeclaraciones(filtros);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold">Declaraciones juradas {ejercicio.anio}</h2>
          <p className="text-sm text-suave">
            Vence el {fechaCalendario(ejercicio.vence_el)}. Por internet: {porInternet(ejercicio).toLowerCase()}.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/comercio/ddjj/configuracion" className={`${CLASE_BOTON_SECUNDARIO} bg-white`}>
            Configuración
          </Link>
          <CargaEnPapel
            ejercicio={ejercicio}
            listas={inicio.datos.listas}
            maxMb={inicio.datos.archivo_max_mb}
            hoy={hoySanJuan()}
          />
        </div>
      </div>
      {bandeja.ok ? (
        <Bandeja
          key={JSON.stringify(filtros)}
          anios={ejercicios.map((e) => e.anio)}
          filtros={filtros}
          inicial={bandeja.datos}
        />
      ) : (
        <Aviso mensaje={bandeja.mensaje} />
      )}
    </div>
  );
}

function Aviso({ mensaje }: { mensaje: string }) {
  return (
    <p role="alert" className="rounded-md border border-borde bg-white p-4 text-sm">
      {mensaje}
    </p>
  );
}
