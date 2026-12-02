import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTs from 'eslint-config-next/typescript';

const configuracion = [
  ...nextVitals,
  ...nextTs,
  { ignores: ['.next/**', 'out/**', 'next-env.d.ts', 'e2e/**'] },
];

export default configuracion;
