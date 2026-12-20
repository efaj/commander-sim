interface Env {}

interface PagesContext {
  request: Request;
  params: { id?: string };
  env: Env;
  waitUntil(promise: Promise<unknown>): void;
}

const NUMERIC_ID_RE = /^\d{1,12}$/;

function isAllowedOrigin(request: Request): boolean {
  const origin = request.headers.get('Origin') || '';
  const referer = request.headers.get('Referer') || '';
  const candidate = origin || referer;
  if (!candidate) return true; // Direct same-origin GET may omit Origin
  try {
    const u = new URL(candidate);
    if (u.hostname === 'commander.efaj.top') return true;
    if (u.hostname.endsWith('.pages.dev')) return true;
    if (u.hostname === 'localhost' || u.hostname === '127.0.0.1') return true;
    return false;
  } catch {
    return false;
  }
}

export async function onRequestGet(context: PagesContext): Promise<Response> {
  const { request, params, waitUntil } = context;
  if (!isAllowedOrigin(request)) {
    return Response.json({ error: 'Forbidden origin' }, { status: 403 });
  }

  const deckId = String(params.id ?? '').trim();
  if (!NUMERIC_ID_RE.test(deckId)) {
    return Response.json({ error: 'Invalid Archidekt deck ID' }, { status: 400 });
  }

  const cacheUrl = new URL(`https://cache.commander.efaj.top/archidekt/${deckId}`);
  const cacheKey = new Request(cacheUrl.toString(), { method: 'GET' });
  const cache = caches.default;
  const cached = await cache.match(cacheKey);
  if (cached) {
    return cached;
  }

  let upstream: Response;
  try {
    upstream = await fetch(`https://archidekt.com/api/decks/${deckId}/`, {
      headers: {
        Accept: 'application/json',
        'User-Agent': 'commander-sim/1.0 (+https://commander.efaj.top)',
      },
    });
  } catch {
    return Response.json({ error: 'Upstream Archidekt request failed' }, { status: 502 });
  }

  if (upstream.status === 429) {
    return Response.json({ error: 'Archidekt rate limited requests' }, { status: 429 });
  }
  if (!upstream.ok) {
    return Response.json(
      { error: `Archidekt returned HTTP ${upstream.status}` },
      { status: upstream.status === 404 ? 404 : 502 },
    );
  }

  const body = await upstream.text();
  const resp = new Response(body, {
    status: 200,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'public, max-age=900',
      'X-Proxy-Cache': 'MISS',
    },
  });
  waitUntil(cache.put(cacheKey, resp.clone()));
  return resp;
}
