/**
 * Outbound link for agent web sources. Any public HTTPS publisher is allowed
 * (the backend already validated and read it), but never credentials,
 * non-standard ports, token-like query parameters or non-HTTPS schemes.
 * Links open with rel="noopener noreferrer".
 */
const SECRET_KEYS = new Set(['api_key','apikey','access_token','token','key','secret','password','auth','signature','sig']);

export function webSourceUrl(raw) {
  try {
    const u = new URL(raw);
    if (u.protocol !== 'https:' || u.username || u.password || (u.port && u.port !== '443')) return null;
    for (const k of u.searchParams.keys()) if (SECRET_KEYS.has(k.toLowerCase())) return null;
    const host = u.hostname.toLowerCase();
    if (host === 'localhost' || host.endsWith('.local') || host.endsWith('.internal') || /^\d+\.\d+\.\d+\.\d+$/.test(host) || host.includes(':')) return null;
    u.hash = '';
    return u.href;
  } catch { return null; }
}
