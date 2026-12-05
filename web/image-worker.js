// Воркер сцены «Изображение»: скачивает, декодирует и разбирает картинку вне
// главного потока, чтобы смена картинки в слайдшоу не давала рывка кадра.
import {analyzeBitmap} from '/static/image-analysis.js';

self.onmessage = async ({data: {ticket, url}}) => {
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error('Изображение недоступно. Выберите другое в коллекции.');
    const bitmap = await createImageBitmap(await response.blob());
    let result;
    try { result = analyzeBitmap(bitmap, (w, h) => new OffscreenCanvas(w, h)); }
    finally { bitmap.close(); }
    self.postMessage({ticket, ...result}, [result.pixels.buffer]);
  } catch (error) {
    self.postMessage({ticket, error: error?.message || 'Не удалось открыть изображение.'});
  }
};
