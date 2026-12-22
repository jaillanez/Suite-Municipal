import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTs from 'eslint-config-next/typescript';

const configuracion = [
  ...nextVitals,
  ...nextTs,
  {
    // Los campos de fecha y de archivo del navegador salen en el idioma del equipo.
    files: ['src/**/*.tsx'],
    ignores: ['src/components/CampoArchivo.tsx', 'src/components/SelectorArchivos.tsx'],
    rules: {
      'no-restricted-syntax': [
        'error',
        {
          selector: 'JSXAttribute[name.name="type"][value.value=/^(date|time|month|week|datetime-local|file)$/]',
          message: 'Usá CampoFecha, CampoHora, CampoFechaHora, CampoMes o CampoArchivo (ver AGENTS.md).',
        },
      ],
    },
  },
  { ignores: ['.next/**', 'out/**', 'next-env.d.ts', 'e2e/**'] },
];

export default configuracion;
