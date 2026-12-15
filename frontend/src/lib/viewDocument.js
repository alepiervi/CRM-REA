import axios from "axios";

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

const MIME_BY_EXT = {
  pdf: "application/pdf", jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", gif: "image/gif",
  webp: "image/webp", txt: "text/plain", heic: "image/heic", bmp: "image/bmp", svg: "image/svg+xml",
};
const VIEWABLE = /^(application\/pdf|image\/(jpeg|png|gif|webp|bmp|svg\+xml)|text\/plain)$/;

async function errorDetail(error) {
  const data = error?.response?.data;
  if (data instanceof Blob) {
    try { return JSON.parse(await data.text()).detail; } catch { return null; }
  }
  return data?.detail;
}

function saveBlob(url, filename) {
  Object.assign(document.createElement("a"), { href: url, download: filename || "documento" }).click();
}

// Apre un documento in una nuova scheda. La scheda viene aperta subito (al click) per non essere
// bloccata dal browser; i formati non visualizzabili (Word, Excel...) vengono scaricati.
export async function viewDocument(documentId, filename) {
  const win = window.open("", "_blank");
  if (win) win.document.write("<p style='font-family:sans-serif;padding:20px'>Caricamento documento...</p>");
  try {
    const res = await axios.get(`${API}/documents/${documentId}/view`, { responseType: "blob" });
    const ext = (filename || "").split(".").pop().toLowerCase();
    let type = (res.headers["content-type"] || "").split(";")[0].trim();
    if (!type || type === "application/octet-stream" || type === "binary/octet-stream") type = MIME_BY_EXT[ext] || type;
    const url = URL.createObjectURL(new Blob([res.data], { type: type || "application/octet-stream" }));
    if (VIEWABLE.test(type) && win) {
      win.location.href = url;
    } else {
      if (win) win.close();
      saveBlob(url, filename);
    }
    setTimeout(() => URL.revokeObjectURL(url), 120000);
    return { ok: true };
  } catch (error) {
    if (win) win.close();
    return { ok: false, message: (await errorDetail(error)) || "Errore nella visualizzazione del documento" };
  }
}
