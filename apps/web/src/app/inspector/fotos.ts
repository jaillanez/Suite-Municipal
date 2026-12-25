const LADO_MAXIMO = 1600;
/** Más grande no pasa por el servidor de la web. */
const ORIGINAL_MAXIMO = 6 * 1024 * 1024;

export const sinPrefijo = (dataUrl: string) => dataUrl.slice(dataUrl.indexOf(',') + 1);

/** La foto achicada a JPEG, en base64: una de la cámara pesa varios MB y con poca señal no sube. */
export async function prepararFoto(archivo: File): Promise<string> {
  try {
    const imagen = await createImageBitmap(archivo, { imageOrientation: 'from-image' });
    const escala = Math.min(1, LADO_MAXIMO / Math.max(imagen.width, imagen.height));
    const lienzo = document.createElement('canvas');
    lienzo.width = Math.round(imagen.width * escala);
    lienzo.height = Math.round(imagen.height * escala);
    const dibujo = lienzo.getContext('2d');
    if (!dibujo) throw new Error('sin lienzo');
    dibujo.drawImage(imagen, 0, 0, lienzo.width, lienzo.height);
    imagen.close();
    return sinPrefijo(lienzo.toDataURL('image/jpeg', 0.85));
  } catch {
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(archivo.type) || archivo.size > ORIGINAL_MAXIMO) {
      throw new Error('No se pudo leer esa foto. Probá sacarla de nuevo.');
    }
    return new Promise((resolver, rechazar) => {
      const lector = new FileReader();
      lector.onload = () => resolver(sinPrefijo(String(lector.result)));
      lector.onerror = () => rechazar(new Error('No se pudo leer esa foto. Probá sacarla de nuevo.'));
      lector.readAsDataURL(archivo);
    });
  }
}
