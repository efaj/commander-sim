import {
  getCachedCards,
  getCachedCombos,
  normCardName,
  putCachedCards,
  putCachedCombos,
} from './cache';
import type { ParsedDeckInput, ScryfallCard } from './types';

const ARCHIDEKT_URL_RE = /^https?:\/\/(?:www\.)?archidekt\.com\/decks\/(\d+)/i;

export function extractArchidektDeckId(text: string): string | null {
  const trimmed = text.trim();
  if (!trimmed || trimmed.includes('\n')) return null;
  const match = ARCHIDEKT_URL_RE.exec(trimmed);
  return match ? match[1] : null;
}

export async function fetchArchidektParsed(
  deckId: string,
  signal?: AbortSignal,
): Promise<{ parsed: ParsedDeckInput; deckName: string }> {
  const resp = await fetch(`/api/proxy/archidekt/${encodeURIComponent(deckId)}`, {
    signal,
    headers: { Accept: 'application/json' },
  });
  if (resp.status === 429) {
    throw new Error(
      `Archidekt rate-limited deck #${deckId}. Export or copy/paste the decklist directly into the box instead.`,
    );
  }
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errJson = (await resp.json()) as { error?: string };
      if (errJson.error) detail = errJson.error;
    } catch {
      // keep status text
    }
    throw new Error(
      `Could not load Archidekt deck #${deckId} (${detail}). Copy/paste the decklist directly instead.`,
    );
  }
  const data = (await resp.json()) as {
    name?: string;
    categories?: Array<{ name?: string; includedInDeck?: boolean }>;
    cards?: Array<{
      quantity?: number;
      categories?: string[];
      card?: { oracleCard?: { name?: string } };
    }>;
  };

  const catMeta = new Map<string, boolean>();
  for (const cat of data.categories ?? []) {
    if (cat.name) catMeta.set(cat.name.toLowerCase(), cat.includedInDeck !== false);
  }

  const commanders: string[] = [];
  const mainboard: string[] = [];
  for (const entry of data.cards ?? []) {
    const qty = Number(entry.quantity ?? 1);
    const name = String(entry.card?.oracleCard?.name ?? '').trim();
    if (!name || qty <= 0) continue;
    const cats = (entry.categories ?? []).map((c) => c.toLowerCase());
    if (cats.includes('commander')) {
      for (let i = 0; i < qty; i += 1) commanders.push(name);
      continue;
    }
    const excluded =
      cats.length > 0 &&
      cats.every(
        (c) => catMeta.get(c) === false || c === 'maybeboard' || c === 'sideboard' || c === 'considering',
      );
    if (!excluded) {
      for (let i = 0; i < qty; i += 1) mainboard.push(name);
    }
  }

  if (commanders.length < 1 || commanders.length > 2) {
    throw new Error(
      `Archidekt deck #${deckId} must have 1 or 2 commanders (found ${commanders.length}).`,
    );
  }
  return {
    parsed: { commanders, mainboard, explicit_commander: true },
    deckName: data.name?.trim() || `Archidekt #${deckId}`,
  };
}

function slimScryfallCard(raw: ScryfallCard): ScryfallCard {
  const faces = Array.isArray(raw.card_faces)
    ? raw.card_faces.map((f) => ({
        name: f.name,
        mana_cost: f.mana_cost,
        cmc: f.cmc,
        type_line: f.type_line,
        oracle_text: f.oracle_text,
        power: f.power,
        toughness: f.toughness,
        colors: f.colors,
        keywords: f.keywords,
        produced_mana: f.produced_mana,
      }))
    : undefined;

  return {
    name: raw.name,
    mana_cost: raw.mana_cost ?? '',
    cmc: typeof raw.cmc === 'number' ? raw.cmc : 0,
    type_line: raw.type_line ?? '',
    oracle_text: raw.oracle_text ?? '',
    power: raw.power ?? '',
    toughness: raw.toughness ?? '',
    color_identity: Array.isArray(raw.color_identity) ? raw.color_identity : [],
    colors: Array.isArray(raw.colors) ? raw.colors : [],
    keywords: Array.isArray(raw.keywords) ? raw.keywords : [],
    produced_mana: Array.isArray(raw.produced_mana) ? raw.produced_mana : [],
    game_changer: Boolean(raw.game_changer),
    layout: raw.layout ?? 'normal',
    ...(faces ? { card_faces: faces } : {}),
  };
}

function lookupCardInMap(map: Map<string, ScryfallCard>, rawName: string): ScryfallCard | null {
  const norm = normCardName(rawName);
  const direct = map.get(norm);
  if (direct) return direct;
  if (norm.includes(' // ')) {
    const front = norm.split(' // ')[0].trim();
    const frontHit = map.get(front);
    if (frontHit) return frontHit;
  }
  return null;
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function resolveScryfallCards(
  names: string[],
  onProgress?: (msg: string) => void,
  signal?: AbortSignal,
): Promise<Map<string, ScryfallCard>> {
  const uniqueNames = Array.from(new Set(names.map((n) => n.trim()).filter(Boolean)));
  const cardMap = await getCachedCards(uniqueNames);

  const missing: string[] = [];
  for (const name of uniqueNames) {
    if (!lookupCardInMap(cardMap, name)) missing.push(name);
  }

  if (missing.length > 0) {
    const batchSize = 75;
    const toStore: ScryfallCard[] = [];
    for (let i = 0; i < missing.length; i += batchSize) {
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      const chunk = missing.slice(i, i + batchSize);
      onProgress?.(
        `Fetching Scryfall cards (${Math.min(i + chunk.length, missing.length)}/${missing.length})...`,
      );
      const resp = await fetch('https://api.scryfall.com/cards/collection', {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({
          identifiers: chunk.map((n) => ({
            name: n.includes(' // ') ? n.split(' // ')[0].trim() : n,
          })),
        }),
      });
      if (resp.status === 429) {
        throw new Error('Scryfall rate limit reached. Wait a moment and run the simulation again.');
      }
      if (!resp.ok) {
        throw new Error(`Scryfall collection request failed (HTTP ${resp.status}).`);
      }
      const payload = (await resp.json()) as { data?: ScryfallCard[] };
      for (const raw of payload.data ?? []) {
        const slim = slimScryfallCard(raw);
        cardMap.set(normCardName(slim.name), slim);
        if (slim.name.includes(' // ')) {
          cardMap.set(normCardName(slim.name.split(' // ')[0]), slim);
        }
        toStore.push(slim);
      }
      if (i + batchSize < missing.length) {
        await delay(110);
      }
    }

    // Fallback fuzzy lookup for any card name not matched exactly (e.g. typos or alternate face names).
    const stillMissing = missing.filter((n) => !lookupCardInMap(cardMap, n));
    for (const rawName of stillMissing) {
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      onProgress?.(`Resolving "${rawName}" via Scryfall...`);
      const q = encodeURIComponent(rawName);
      const resp = await fetch(`https://api.scryfall.com/cards/named?fuzzy=${q}`, {
        signal,
        headers: { Accept: 'application/json' },
      });
      if (!resp.ok) {
        throw new Error(`Card not found on Scryfall: "${rawName}". Check the spelling and try again.`);
      }
      const slim = slimScryfallCard((await resp.json()) as ScryfallCard);
      cardMap.set(normCardName(rawName), slim);
      cardMap.set(normCardName(slim.name), slim);
      if (slim.name.includes(' // ')) {
        cardMap.set(normCardName(slim.name.split(' // ')[0]), slim);
      }
      toStore.push(slim);
      await delay(110);
    }

    await putCachedCards(toStore);
  }

  return cardMap;
}

export function resolveCardListOrThrow(
  names: string[],
  cardMap: Map<string, ScryfallCard>,
): ScryfallCard[] {
  return names.map((n) => {
    const hit = lookupCardInMap(cardMap, n);
    if (!hit) {
      throw new Error(`Missing Scryfall data for "${n}".`);
    }
    return hit;
  });
}

async function sha256Hex(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('');
}

export async function fetchSpellbookVariants(
  commanders: string[],
  mainboard: string[],
  signal?: AbortSignal,
): Promise<Array<Record<string, unknown>>> {
  const uniqCmdrs = Array.from(new Set(commanders.map((c) => c.trim()).filter(Boolean))).sort();
  const uniqMain = Array.from(new Set(mainboard.map((m) => m.trim()).filter(Boolean))).sort();
  if (uniqCmdrs.length === 0 || uniqMain.length === 0) return [];

  const hash = await sha256Hex(JSON.stringify({ commanders: uniqCmdrs, main: uniqMain }));
  const cached = await getCachedCombos(hash);
  if (cached !== null) return cached;

  try {
    const resp = await fetch('/api/proxy/spellbook', {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({
        commanders: uniqCmdrs,
        main: uniqMain,
      }),
    });
    if (!resp.ok) return [];
    const data = (await resp.json()) as {
      included?: Array<Record<string, unknown>>;
      results?: { included?: Array<Record<string, unknown>> };
    };
    const variants = Array.isArray(data.included)
      ? data.included
      : Array.isArray(data.results?.included)
        ? data.results.included
        : [];
    await putCachedCombos(hash, variants);
    return variants;
  } catch (err) {
    if ((err as DOMException)?.name === 'AbortError') throw err;
    // Graceful degradation: built-in combo pair detection still runs inside commander_sim.
    return [];
  }
}
