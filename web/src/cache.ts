import type { SavedSimPrefs, ScryfallCard } from './types';

const DB_NAME = 'commander-sim-cache';
const DB_VERSION = 1;
const STORE_CARDS = 'scryfall';
const STORE_COMBOS = 'spellbook';
const PREFS_KEY = 'commander-sim:prefs:v1';

const CARD_TTL_MS = 1000 * 60 * 60 * 24 * 14; // 14 days
const COMBO_TTL_MS = 1000 * 60 * 60 * 24; // 24 hours

interface CacheEntry<T> {
  key: string;
  value: T;
  savedAt: number;
}

let dbPromise: Promise<IDBDatabase | null> | null = null;

function openCacheDb(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === 'undefined') return Promise.resolve(null);
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve) => {
    try {
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_CARDS)) {
          db.createObjectStore(STORE_CARDS, { keyPath: 'key' });
        }
        if (!db.objectStoreNames.contains(STORE_COMBOS)) {
          db.createObjectStore(STORE_COMBOS, { keyPath: 'key' });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
  return dbPromise;
}

async function idbGet<T>(storeName: string, key: string, maxAgeMs: number): Promise<T | null> {
  const db = await openCacheDb();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(storeName, 'readonly');
      const req = tx.objectStore(storeName).get(key);
      req.onsuccess = () => {
        const entry = req.result as CacheEntry<T> | undefined;
        if (!entry || Date.now() - entry.savedAt > maxAgeMs) {
          resolve(null);
          return;
        }
        resolve(entry.value);
      };
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

async function idbPut<T>(storeName: string, key: string, value: T): Promise<void> {
  const db = await openCacheDb();
  if (!db) return;
  return new Promise((resolve) => {
    try {
      const tx = db.transaction(storeName, 'readwrite');
      const entry: CacheEntry<T> = { key, value, savedAt: Date.now() };
      tx.objectStore(storeName).put(entry);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch {
      resolve();
    }
  });
}

export function normCardName(name: string): string {
  return name.trim().toLowerCase().replace(/\s+/g, ' ');
}

export async function getCachedCards(names: string[]): Promise<Map<string, ScryfallCard>> {
  const hits = new Map<string, ScryfallCard>();
  const unique = Array.from(new Set(names.map(normCardName).filter(Boolean)));
  await Promise.all(
    unique.map(async (key) => {
      const card = await idbGet<ScryfallCard>(STORE_CARDS, key, CARD_TTL_MS);
      if (card) hits.set(key, card);
    }),
  );
  return hits;
}

export async function putCachedCards(cards: ScryfallCard[]): Promise<void> {
  await Promise.all(
    cards.map(async (card) => {
      const key = normCardName(card.name);
      if (!key) return;
      await idbPut(STORE_CARDS, key, card);
      if (card.name.includes(' // ')) {
        const front = normCardName(card.name.split(' // ')[0]);
        if (front) await idbPut(STORE_CARDS, front, card);
      }
    }),
  );
}

export async function getCachedCombos(hash: string): Promise<Array<Record<string, unknown>> | null> {
  return idbGet<Array<Record<string, unknown>>>(STORE_COMBOS, hash, COMBO_TTL_MS);
}

export async function putCachedCombos(
  hash: string,
  variants: Array<Record<string, unknown>>,
): Promise<void> {
  await idbPut(STORE_COMBOS, hash, variants);
}

export async function clearAllCaches(): Promise<void> {
  const db = await openCacheDb();
  if (!db) return;
  await new Promise<void>((resolve) => {
    try {
      const tx = db.transaction([STORE_CARDS, STORE_COMBOS], 'readwrite');
      tx.objectStore(STORE_CARDS).clear();
      tx.objectStore(STORE_COMBOS).clear();
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    } catch {
      resolve();
    }
  });
}

export function loadSavedPrefs(): Partial<SavedSimPrefs> {
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? (parsed as Partial<SavedSimPrefs>) : {};
  } catch {
    return {};
  }
}

export function savePrefs(prefs: SavedSimPrefs): void {
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // Ignore storage quota errors cleanly.
  }
}
