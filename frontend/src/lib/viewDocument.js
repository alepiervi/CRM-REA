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

const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Mostra il file letto da Aruba Drive con l'intestazione del percorso Aruba
function renderViewer(win, url, type, filename, arubaPath) {
  const body = type.startsWith("image/")
    ? `<div style="flex:1;overflow:auto;display:flex;align-items:center;justify-content:center;background:#e2e8f0"><img src="${url}" style="max-width:100%;max-height:100%" alt=""></div>`
    : `<iframe src="${url}" style="flex:1;border:0;width:100%;background:#fff" title="documento"></iframe>`;
  win.document.open();
  win.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>${esc(filename || "Documento")} - Aruba Drive</title></head>
<body style="margin:0;height:100vh;display:flex;flex-direction:column;font-family:sans-serif">
<div style="padding:10px 16px;background:#0f172a;color:#fff;display:flex;gap:12px;align-items:center;font-size:14px">
<strong style="color:#f97316">Aruba Drive</strong><span style="opacity:.85;word-break:break-all">${esc(arubaPath || filename || "")}</span>
<a href="${url}" download="${esc(filename || "documento")}" style="margin-left:auto;color:#fff">Scarica</a></div>${body}</body></html>`);
  win.document.close();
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
      const arubaPath = decodeURIComponent(res.headers["x-aruba-path"] || "");
      renderViewer(win, url, type, filename, arubaPath);
    } else {
      if (win) win.close();
      saveBlob(url, filename);
    }
    if (!VIEWABLE.test(type) || !win) setTimeout(() => URL.revokeObjectURL(url), 120000);
    return { ok: true };
  } catch (error) {
    if (win) win.close();
    return { ok: false, message: (await errorDetail(error)) || "Errore nella visualizzazione del documento" };
  }
}
