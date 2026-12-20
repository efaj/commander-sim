export interface ScryfallCard {
  name: string;
  mana_cost?: string;
  cmc?: number;
  type_line?: string;
  oracle_text?: string;
  power?: string;
  toughness?: string;
  color_identity?: string[];
  colors?: string[];
  keywords?: string[];
  produced_mana?: string[];
  game_changer?: boolean;
  layout?: string;
  card_faces?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface ParsedDeckInput {
  commanders: string[];
  mainboard: string[];
  explicit_commander: boolean;
}

export interface ComboLine {
  id: string;
  label: string;
  is_early_two_card: boolean;
  extra_mana_needed: number;
  extra_required_cards: number;
  bracket_tag: string;
  produces: string[];
}

export interface BracketAudit {
  bracket: number;
  bracket_legal?: boolean;
  bracket_3_legal: boolean;
  game_changer_count: number;
  game_changers: string[];
  permanent_fast_mana_gc_count?: number;
  mld_count?: number;
  two_card_combos: string[];
  land_count: number;
  mdfc_land_count: number;
  avg_nonland_cmc: number;
  ramp_count: number;
  stack_interaction_count: number;
  draw_engine_count: number;
  detected_archetypes: string[];
  warnings: string[];
}

export interface SimulationReport {
  commander_name: string;
  bracket: number;
  runs: number;
  pct_mana_screw_t4: number;
  pct_color_screw_t4: number;
  mean_mana_t2: number;
  mean_mana_t4: number;
  mean_mana_t6: number;
  pct_commander_by_t3: number;
  pct_commander_by_t4: number;
  median_commander_turn: number;
  mean_commander_removals_by_t6: number;
  pct_engine_online_t4: number;
  pct_survived_by_t4: number;
  pct_survived_by_t6?: number;
  pct_wincon_ready_by_t6: number;
  pct_wincon_ready_by_t8?: number;
  pct_win_before_loss_by_t6: number;
  pct_win_before_loss_by_t8?: number;
  mean_disruptions_by_t6: number;
  mean_dead_cards_in_hand_t4: number;
  mean_basic_fails_to_find: number;
  audit: BracketAudit;
}

export interface SimDeckPayload {
  label: string;
  deck_name: string;
  commander_name: string;
  commanders: string[];
  total_cards: number;
  decklist_text: string;
  combos: ComboLine[];
  report: SimulationReport;
}

export interface SimMetricDelta {
  a: number;
  b: number;
  delta: number;
  better: 'higher' | 'lower' | 'neutral';
  improved: boolean | null;
}

export interface SimComparison {
  removed_from_a: string[];
  added_in_b: string[];
  unchanged_count: number;
  total_swaps: number;
  deltas: Record<string, SimMetricDelta>;
}

export interface SimResultPayload {
  bracket: number;
  bracket_label: string;
  runs: number;
  turns: number;
  seed: number;
  optimization_goal: string;
  cached_a: boolean;
  cached_b: boolean;
  deck_a: SimDeckPayload;
  deck_b: SimDeckPayload | null;
  comparison: SimComparison | null;
  locked_cards_applied: string[];
  agent_prompt_markdown: string;
}

export interface SavedSimPrefs {
  deckA: string;
  deckB: string;
  enableB: boolean;
  bracket: string;
  runs: string;
  goal: string;
  mustKeep: string;
  constraints: string;
  oppSpeed: string;
  cmdrDisrupt: string;
  seed: string;
}
