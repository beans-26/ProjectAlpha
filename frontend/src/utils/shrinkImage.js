/**
 * Shrink a photo in the browser before it is uploaded.
 *
 * Phone screenshots are often 2-5 MB. Scaled to at most `maxSide` pixels and saved as JPEG they are
 * usually a few hundred KB, the text stays readable, uploads are faster on mobile data, and several
 * screenshots fit in one request. If anything goes wrong, or the result isn't smaller, the original
 * file is returned unchanged.
 */
export async function shrinkImage(file, { maxSide = 1600, quality = 0.85 } = {}) {
  if (typeof document === "undefined" || !file) return file;
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const image = new Image();
      image.onload = () => resolve(image);
      image.onerror = reject;
      image.src = url;
    });
    const width = img.naturalWidth;
    const height = img.naturalHeight;
    if (!width || !height) return file;
    const scale = Math.min(1, maxSide / Math.max(width, height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) return file;
    // JPEG has no transparency: paint white first so transparent areas don't turn black.
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    if (!blob || blob.size >= file.size) return file;
    const base = (file.name || "screenshot").replace(/\.[^.]+$/, "");
    return new File([blob], `${base}.jpg`, { type: "image/jpeg", lastModified: Date.now() });
  } catch {
    return file;
  } finally {
    URL.revokeObjectURL(url);
  }
}
