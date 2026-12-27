import { NextRequest } from 'next/server';
import * as client from 'openid-client';
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('server-only', () => ({}));
vi.mock('openid-client', async (original) => ({
  ...(await original<typeof import('openid-client')>()),
  refreshTokenGrant: vi.fn(),
}));
vi.mock('./oidc', () => ({ proveedorPortal: vi.fn(async () => ({})) }));

import { COOKIE_SESION, sellarSesion } from '../sesion';
import { proxyPortal } from './proxy';
import { COOKIE_SESION_PORTAL, rutaPortalSegura } from './sesion';

const SECRETO = 'prueba-no-es-un-secreto-real-0123456789';
const renovar = vi.mocked(client.refreshTokenGrant);
const ahora = () => Math.floor(Date.now() / 1000);

async function pedido(ruta: string, venceEn: number | null, cookie = COOKIE_SESION_PORTAL) {
  const p = new NextRequest(`http://localhost:3000${ruta}`);
  if (venceEn !== null) {
    p.cookies.set(cookie, await sellarSesion({ accessToken: 'at', refreshToken: 'rt', venceEn }, SECRETO));
  }
  return p;
}

beforeEach(() => {
  vi.stubEnv('APP_URL', 'http://localhost:3000');
  vi.stubEnv('PORTAL_URL', 'http://localhost:3000');
  vi.stubEnv('PORTAL_OIDC_ISSUER', 'http://localhost:8080/realms/comercios');
  vi.stubEnv('SESSION_SECRET', SECRETO);
  renovar.mockReset();
});

describe('proxyPortal', () => {
  it('apagado, no existe', async () => {
    vi.stubEnv('PORTAL_OIDC_ISSUER', '');
    expect((await proxyPortal(await pedido('/mi-cuenta', null))).status).toBe(404);
  });

  it('la entrada se abre sin ingresar; una declaración, no', async () => {
    expect((await proxyPortal(await pedido('/mi-cuenta', null))).headers.get('x-middleware-next')).toBe('1');
    const r = await proxyPortal(await pedido('/mi-cuenta/declaraciones/1', null));
    expect(r.headers.get('location')).toBe(
      'http://localhost:3000/mi-cuenta/ingresar?volver=%2Fmi-cuenta%2Fdeclaraciones%2F1',
    );
  });

  it('desde la dirección del municipio manda al sitio de Comercio, y ahí no redirige', async () => {
    vi.stubEnv('PORTAL_URL', 'http://comercio.test');
    const en = async (host: string) => {
      const p = await pedido('/mi-cuenta?aviso=x', null);
      p.headers.set('host', host);
      return proxyPortal(p);
    };
    expect((await en('localhost:3000')).headers.get('location')).toBe('http://comercio.test/mi-cuenta?aviso=x');
    expect((await en('comercio.test')).headers.get('x-middleware-next')).toBe('1');
  });

  it('la sesión del municipio no sirve acá', async () => {
    const r = await proxyPortal(await pedido('/mi-cuenta/declaraciones/1', ahora() + 200, COOKIE_SESION));
    expect(r.headers.get('location')).toContain('/mi-cuenta/ingresar');
  });

  it('renueva el token vencido', async () => {
    renovar.mockResolvedValue({ access_token: 'n', refresh_token: 'r', expires_in: 300 } as never);
    const r = await proxyPortal(await pedido('/mi-cuenta/declaraciones/1', ahora() - 60));
    expect(r.cookies.get(COOKIE_SESION_PORTAL)?.path).toBe('/mi-cuenta');
  });

  it('con la sesión terminada, la entrada se muestra sin sesión', async () => {
    const error = new client.ResponseBodyError('x', {
      cause: { error: 'invalid_grant' },
      response: new Response(null, { status: 400 }),
    } as never);
    renovar.mockRejectedValue(error);
    const r = await proxyPortal(await pedido('/mi-cuenta', ahora() - 60));
    expect(r.headers.get('x-middleware-next')).toBe('1');
    expect(r.cookies.get(COOKIE_SESION_PORTAL)?.value).toBe('');
  });
});

it('después de ingresar solo vuelve a páginas del portal', () => {
  expect(rutaPortalSegura('/mi-cuenta/declaraciones/1?a=2')).toBe('/mi-cuenta/declaraciones/1?a=2');
  for (const mala of ['//otro.test', '/mi-cuenta//otro.test', '/mi-cuentas', '/inicio', '/mi-cuenta\\x', null]) {
    expect(rutaPortalSegura(mala)).toBe('/mi-cuenta');
  }
});
