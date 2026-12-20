interface Env {}

interface PagesContext {
  request: Request;
  env: Env;
  waitUntil(promise: Promise<unknown>): void;
}

const SPELLBOOK_URL = 'https://backend.commanderspellbook.com/find-my-combos';

function isAllowedOrigin(request: Request): boolean {
  const origin = request.headers.get('Origin') || '';
  const referer = request.headers.get('Referer') || '';
  const candidate = origin || referer;
  if (!candidate) return true;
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

async function sha256Hex(text: string): Promise<string> {
  const data = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest('SHA-256', data);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
}

export async function onRequestPost(context: PagesContext): Promise<Response> {
  const { request, waitUntil } = context;
  if (!isAllowedOrigin(request)) {
    return Response.json({ error: 'Forbidden origin' }, { status: 403 });
  }

  let body: { commanders?: unknown; main?: unknown };
  try {
    body = (await request.json()) as { commanders?: unknown; main?: unknown };
  } catch {
    return Response.json({ error: 'Invalid JSON body' }, { status: 400 });
  }

  const rawCmdrs = Array.isArray(body.commanders) ? body.commanders : [];
  const rawMain = Array.isArray(body.main) ? body.main : [];
  const commanders = Array.from(
    new Set(rawCmdrs.map((c) => String(c ?? '').trim()).filter((s) => s.length > 0 && s.length <= 120)),
  ).sort();
  const main = Array.from(
    new Set(rawMain.map((m) => String(m ?? '').trim()).filter((s) => s.length > 0 && s.length <= 120)),
  ).sort();

  if (commanders.length < 1 || commanders.length > 2) {
    return Response.json({ error: 'Expected 1 or 2 commanders' }, { status: 400 });
  }
  if (main.length < 1 || main.length > 120) {
    return Response.json({ error: 'Expected 1..120 unique mainboard cards' }, { status: 400 });
  }

  const hash = await sha256Hex(JSON.stringify({ commanders, main }));
  const cacheKey = new Request(`https://cache.commander.efaj.top/spellbook/${hash}`, {
    method: 'GET',
  });
  const cache = caches.default;
  const cached = await cache.match(cacheKey);
  if (cached) {
    return cached;
  }

  const reqPayload = {
    commanders: commanders.map((card) => ({ card, quantity: 1 })),
    main: main.map((card) => ({ card, quantity: 1 })),
  };

  let included: unknown[] = [];
  let nextUrl: string | null = SPELLBOOK_URL;
  let pages = 0;

  try {
    while (nextUrl && pages < 4) {
      pages += 1;
      const upstream = await fetch(nextUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'User-Agent': 'commander-sim/1.0 (+https://commander.efaj.top)',
        },
        body: JSON.stringify(reqPayload),
      });
      if (!upstream.ok) {
        return Response.json(
          { error: `Spellbook returned HTTP ${upstream.status}` },
          { status: upstream.status === 429 ? 429 : 502 },
        );
      }
      const data = (await upstream.json()) as {
        results?: { included?: unknown[] };
        next?: string | null;
      };
      const pageInc = data.results?.included;
      if (Array.isArray(pageInc)) {
        included = included.concat(pageInc);
      }
      if (typeof data.next === 'string' && data.next.startsWith(SPELLBOOK_URL)) {
        nextUrl = data.next !== SPELLBOOK_URL ? data.next : null;
      } else {
        nextUrl = null;
      }
    }
  } catch {
    return Response.json({ error: 'Upstream Spellbook request failed' }, { status: 502 });
  }

  const resp = new Response(JSON.stringify({ included }), {
    status: 200,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'public, max-age=86400',
      'X-Proxy-Cache': 'MISS',
    },
  });
  waitUntil(cache.put(cacheKey, resp.clone()));
  return resp;
}
