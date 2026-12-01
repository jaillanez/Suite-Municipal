import { EncryptJWT, jwtDecrypt } from 'jose';

/**
 * Cifrado autenticado (A256GCM) de los datos de la cookie de sesión. La cookie no se puede leer
 * ni alterar sin la clave del servidor. La clave de 256 bits se deriva del secreto con SHA-256.
 */
async function clave(secreto: string): Promise<Uint8Array> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(secreto));
  return new Uint8Array(digest);
}

export async function cifrar(
  datos: Record<string, unknown>,
  secreto: string,
  duracionSegundos: number,
): Promise<string> {
  return new EncryptJWT(datos)
    .setProtectedHeader({ alg: 'dir', enc: 'A256GCM' })
    .setIssuedAt()
    .setExpirationTime(`${duracionSegundos}s`)
    .encrypt(await clave(secreto));
}

export async function descifrar<T>(token: string, secreto: string): Promise<T | null> {
  try {
    const { payload } = await jwtDecrypt(token, await clave(secreto));
    return payload as T;
  } catch {
    return null;
  }
}
