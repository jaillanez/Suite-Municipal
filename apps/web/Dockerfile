# Imagen de la web de 1908 (Next.js standalone). Contexto de build: la RAÍZ del repo
# (workspace pnpm). Se usa para el entorno de PRUEBAS del servidor (infra/pruebas).
#   docker build -f apps/web/Dockerfile .
# La configuración (APP_URL, OIDC_*, SESSION_SECRET...) se lee al ejecutar, no al compilar:
# la misma imagen sirve para cualquier dirección.

FROM node:22.18.0-bookworm-slim AS builder
ENV PNPM_HOME=/pnpm PATH=/pnpm:$PATH NEXT_TELEMETRY_DISABLED=1
RUN corepack enable && corepack prepare pnpm@10.28.2 --activate
WORKDIR /app
COPY pnpm-lock.yaml pnpm-workspace.yaml package.json ./
COPY apps/web/package.json ./apps/web/package.json
RUN pnpm install --frozen-lockfile --filter @municipal/web...
COPY apps/web ./apps/web
# Valores de compilación, no secretos (igual que en CI): el build no se conecta a nada.
RUN APP_URL=http://localhost:3000 API_URL=http://localhost:8000 \
    OIDC_ISSUER=http://localhost:8080/realms/rivadavia OIDC_CLIENT_ID=suite-municipal-web \
    OIDC_CLIENT_SECRET=solo-build SESSION_SECRET=solo-build-no-es-un-secreto-real-0123456789 \
    NODE_ENV=production pnpm --filter @municipal/web build

FROM node:22.18.0-bookworm-slim AS runtime
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0 \
    TZ=America/Argentina/San_Juan
WORKDIR /app
COPY --from=builder --chown=node:node /app/apps/web/.next/standalone ./
COPY --from=builder --chown=node:node /app/apps/web/.next/static ./apps/web/.next/static
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["node", "-e", "require('http').get('http://127.0.0.1:3000/',r=>process.exit(r.statusCode<500?0:1)).on('error',()=>process.exit(1))"]
CMD ["node", "apps/web/server.js"]
