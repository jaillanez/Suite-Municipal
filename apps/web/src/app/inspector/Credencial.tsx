'use client';

import { useState } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { fechaHora } from '@/lib/fechas';
import { type Credencial as Datos, almacenDelNavegador as almacen } from '@/lib/inspector/almacen';
import { actualizarCredencial } from '@/lib/inspector/jornada';

import { prepararFoto } from './fotos';
import { enviar, leer } from './red';

/** La credencial con el QR que cualquiera puede escanear para ver que el inspector es del municipio. */
export function Credencial({
  credencial,
  conectado,
  releer,
}: {
  credencial: Datos | null;
  conectado: boolean;
  releer: () => Promise<void>;
}) {
  const [estado, setEstado] = useState('');
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  if (!credencial) {
    return <p className="rounded-lg border border-borde bg-white p-4">Con conexión, tocá «Actualizar» para bajar tu credencial.</p>;
  }

  async function subir(archivo: File | undefined) {
    if (!archivo) return;
    setError('');
    setEstado('Subiendo la foto…');
    try {
      await enviar('PUT', 'credencial/foto', { contenido_base64: await prepararFoto(archivo) });
      await actualizarCredencial(almacen, leer);
      await releer();
      setVersion((v) => v + 1);
      setEstado('La foto quedó guardada.');
    } catch (e) {
      setEstado('');
      setError(e instanceof Error ? e.message : 'No se pudo subir la foto.');
    }
  }

  return (
    <>
      <section className="rounded-lg border border-borde bg-white p-5 text-center">
        {credencial.tiene_foto && conectado && (
          // eslint-disable-next-line @next/next/no-img-element -- la sirve la API, no hay qué optimizar
          <img
            src={`${new URL(credencial.direccion).pathname}/foto?v=${version}`}
            alt="Tu foto"
            className="mx-auto mb-3 size-32 rounded-lg object-cover"
          />
        )}
        <p className="text-xl font-semibold">{credencial.nombre}</p>
        <p>Inspector municipal</p>
        {/* El dibujo lo hace nuestra API a partir de una dirección propia. */}
        <div
          role="img"
          aria-label="Código QR para verificar la credencial"
          className="mx-auto mt-4 w-56 [&>svg]:h-auto [&>svg]:w-full"
          dangerouslySetInnerHTML={{ __html: conVista(credencial.qr) }}
        />
        <p className="mt-3 text-sm text-suave">Vence el {fechaHora(credencial.vence_en)}</p>
      </section>
      <div>
        <label htmlFor="c-foto" className="text-sm font-medium">
          {credencial.tiene_foto ? 'Cambiar mi foto' : 'Agregar mi foto'}
        </label>
        <CampoArchivo
          id="c-foto"
          accept="image/*"
          boton="Elegir foto"
          disabled={!conectado}
          onChange={(e) => void subir(e.target.files?.[0])}
        />
        {!conectado && <p className="mt-1 text-sm text-suave">Necesitás conexión para cambiarla.</p>}
        <p role="status" className="mt-1 text-sm">
          {estado}
        </p>
        {error && (
          <p role="alert" className="mt-1 text-sm text-error">
            {error}
          </p>
        )}
      </div>
    </>
  );
}

/** El dibujo viene con ancho y alto fijos: con viewBox se agranda al lugar que tiene. */
function conVista(svg: string): string {
  const medidas = /width="(\d+)" height="(\d+)"/.exec(svg);
  return medidas && !svg.includes('viewBox') ? svg.replace(medidas[0], `viewBox="0 0 ${medidas[1]} ${medidas[2]}"`) : svg;
}
