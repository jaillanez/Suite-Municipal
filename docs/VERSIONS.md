# Versiones fijadas

Se alinean con suite-tarjeta (rama `produccion`, 29/11/2026). El lock exacto está en
`apps/api/uv.lock`.

| Componente | Versión | Nota |
| --- | --- | --- |
| Python | 3.14 (`~=3.14.6`) | suite-tarjeta usa 3.14.7; el entorno de pruebas de esta etapa solo tenía 3.14.6 disponible |
| PostgreSQL | 18.6 | Docker de desarrollo y CI |
| FastAPI | 0.141.1 | |
| uvicorn | 0.52.4 | |
| SQLAlchemy | 2.0.52 | |
| psycopg | 3.3.5 | |
| Pydantic | 2.13.5 | |
| pydantic-settings | 2.15.0 | |
| Alembic | 1.19.1 | |
| httpx | 0.28.1 | |
| pypdf | 7.2.0 | lectura del resumen en PDF del Banco San Juan; pura Python, sin dependencias, mantenida activamente; los avisos de seguridad revisados afectan versiones anteriores a 6.21 |
| xlrd | 2.0.2 | lectura del Excel viejo (.xls, Excel 97-2003) que baja el home banking del Banco Nación; pura Python, sin dependencias, solo lee .xls; última versión de junio de 2025, sin avisos de seguridad publicados |
| segno | 1.6.6 | códigos QR (SVG) para el parabrisas de las unidades de Flota; pura Python, sin dependencias; última versión de marzo de 2025, sin avisos de seguridad conocidos (no se pudo consultar OSV desde el entorno de desarrollo) |
| fpdf2 | 2.9.0 | arma el PDF del expediente completo (carátula, índice, actuaciones) y el de cada nota; el Word (.docx) de cada nota se arma sin dependencias nuevas; pura Python, última versión de octubre de 2026; trae Pillow 13.0.0 (fotos adjuntas) y fontTools 4.69.1; sin avisos de seguridad en PyPI al 12/12/2026 |
| ruff / mypy / pytest | 0.16.5 / 2.3.1 / 9.1.1 | desarrollo |
| Keycloak | 26.8.2 | Docker de desarrollo (imagen de Docker Hub) |
| Mailpit | 1.29.1 | solo desarrollo |
| Node.js / pnpm | 22 o superior / 10.28.2 | `packageManager` en `package.json` |
| Next.js / React / TypeScript | 16.5.1 / 19.2.8 / 5.9.3 | 16.5.1 corrige los avisos de seguridad de 16.3.4 (`pnpm audit` sin avisos al 14/12/2026) |
| Tailwind CSS | 4.3.3 | |
| openid-client | 6.9.0 | login OIDC con PKCE desde el servidor de Next |
| jose | 6.2.17 | cifrado de la cookie de sesión |
| lucide-react | 1.40.0 | íconos |
| @xyflow/react (React Flow) | 13.1.0 | lienzo del editor de recorridos (arrastrar cajas, unir con flechas, zoom); licencia MIT, publicado el 10/12/2026; trae zustand y classcat; sin avisos de seguridad en `pnpm audit` al 13/12/2026 |
| TipTap (@tiptap/react, pm, core, starter-kit, extension-text-align) | 3.35.2 | editor de las notas con formato (negrita, cursiva, subrayado, alineación, sangría, listas); licencia MIT, mantenido activamente; sin avisos de seguridad en `pnpm audit` al 14/12/2026. El servidor no confía en el HTML: lo vuelve a leer con una lista cerrada de formatos |
| pdfjs-dist (PDF.js) | 6.5.438 | muestra los PDF en una ventana, también en celulares, donde el navegador no los dibuja dentro de la página; de Mozilla, Apache-2.0, mantenimiento activo, sin avisos de seguridad en `pnpm audit` al 25/12/2026; se baja recién al abrir un PDF |
| ESLint / Vitest | 9.39.5 / 3.2.4 | desarrollo |

El lock exacto del frontend está en `pnpm-lock.yaml`.
