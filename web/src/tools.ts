export interface CommanderToolLink {
  id: string;
  title: string;
  badge: string;
  description: string;
  navLabel: string;
  href: string;
  external: boolean;
  ctaLabel: string;
  highlights: string[];
}

export const COMMANDER_TOOLS: CommanderToolLink[] = [
  {
    id: 'simulator',
    title: 'Commander Deck Simulator',
    badge: 'Monte Carlo + Bracket Auditor',
    description:
      'Run 250–2,000 mechanics-aware games entirely in your browser via WebAssembly. Benchmark mana screw, commander curve, pod survival, A/B swaps, and generate copy-paste AI optimization prompts.',
    navLabel: 'Simulator',
    href: '/simulator',
    external: false,
    ctaLabel: 'Open Simulator',
    highlights: [
      'Brackets 1–5 Dec 14 auditor & setup-turn pacing advisories',
      '4-Seat Interactive Pod simulator + cEDH pillar presets',
      'Side-by-side A/B card swap delta table & IndexedDB caching',
    ],
  },
  {
    id: 'how-it-works',
    title: 'How the Simulator & Parser Work',
    badge: 'Player Guide + Source Links',
    description:
      'Plain-English documentation explaining how decklists and Oracle text are parsed, how mulligans and tutors decide, how stack counterwars run, and how Bracket 1–5 scorecards work.',
    navLabel: 'How It Works',
    href: '/how-it-works',
    external: false,
    ctaLabel: 'Read Guide',
    highlights: [
      'Zero card-name hardcoding: Oracle AST & Scryfall profiler',
      'Exact mulligan, London bottoming & tutor priority ladders',
      'Direct GitHub source-code line links for every claim',
    ],
  },
  {
    id: 'commander-dial',
    title: 'Open Commander Dial',
    badge: 'Life & Commander Tracker',
    description:
      'Fast, clean tabletop Commander life counter, commander damage tracker, and game utility dial built for pods playing in person or over webcam.',
    navLabel: 'Commander Dial',
    href: 'https://efaj.github.io/open-commander-dial/',
    external: true,
    ctaLabel: 'Launch Dial',
    highlights: [
      'Instant browser load with zero sign-up',
      'Commander damage & pod life tracking',
      'Works on phones, tablets & laptops',
    ],
  },
];
