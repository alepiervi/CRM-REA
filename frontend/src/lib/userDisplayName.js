import axios from "axios";

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;
const TTL_MS = 5 * 60 * 1000;
const cache = new Map();

// Nome visualizzabile utente con cache condivisa (evita richieste ripetute per lo stesso utente)
export function fetchUserDisplayName(userId) {
  const hit = cache.get(userId);
  if (hit && Date.now() - hit.at < TTL_MS) return hit.promise;
  const promise = axios.get(`${API}/users/display-name/${userId}`).then((r) => r.data);
  promise.catch(() => cache.delete(userId));
  cache.set(userId, { promise, at: Date.now() });
  return promise;
}
