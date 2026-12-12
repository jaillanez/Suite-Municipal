'use client';

import { Eye, EyeOff } from 'lucide-react';
import { useState } from 'react';

import { CLASE_CAMPO } from '@/components/Modal';

/** Campo de contraseña con botón para mostrar u ocultar lo escrito. */
export function CampoClave({
  id,
  name,
  required = false,
  minLength,
  autoComplete = 'off',
}: {
  id: string;
  name: string;
  required?: boolean;
  minLength?: number;
  autoComplete?: string;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative">
      <input
        id={id}
        name={name}
        type={visible ? 'text' : 'password'}
        required={required}
        minLength={minLength}
        maxLength={128}
        autoComplete={autoComplete}
        className={`${CLASE_CAMPO} pr-11`}
      />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        aria-label={visible ? 'Ocultar la clave' : 'Mostrar la clave'}
        aria-pressed={visible}
        className="absolute top-1/2 right-1 mt-0.5 -translate-y-1/2 rounded p-2 text-suave hover:text-texto"
      >
        {visible ? <EyeOff aria-hidden className="size-4" /> : <Eye aria-hidden className="size-4" />}
      </button>
    </div>
  );
}
