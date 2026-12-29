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

export interface BracketAdvisory {
  code: string;
  severity: 'info' | 'caution' | 'mismatch';
  category: 'pacing' | 'telegraphing' | 'extra_turns' | 'stax_pressure' | 'consistency' | 'readiness';
  title: string;
  detail: string;
  suggested_bracket?: number | null;
}

export type CriterionStatus = 'pass' | 'caution' | 'fail' | 'info';

export interface BracketCriterionResult {
  id: 'deck_restrictions' | 'setup_turns' | 'win_style' | 'table_pressure' | 'velocity_and_turns';
  criterion: string;
  expectation: string;
  status: CriterionStatus;
  verdict_label: string;
  evidence: string;
  suggested_bracket?: number | null;
}

export interface BracketAudit {
  bracket?: number;
  target_bracket?: number;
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
  advisories?: BracketAdvisory[];
  advisory_warnings?: string[];
  bracket_overview?: string;
  criteria_report?: BracketCriterionResult[];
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
  expected_setup_turns?: number;
  win_turn_histogram?: Record<string, number>;
  total_win_rate_pct?: number;
  pct_win_before_setup_turns?: number;
  median_win_turn?: number | null;
  p25_win_turn?: number | null;
  pct_abrupt_wins?: number;
  advisories?: BracketAdvisory[];
  advisory_warnings?: string[];
  bracket_overview?: string;
  criteria_report?: BracketCriterionResult[];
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

export interface PodSeatReport {
  name: string;
  wins: number;
  win_rate_pct: number;
  combo_wins: number;
  combat_wins: number;
  alt_wins: number;
  median_win_turn: number | null;
  survival_pct: number;
  self_losses: number;
  mean_mana_drained: number;
  mean_counters_cast: number;
  mean_counterwars_won: number;
  mean_cards_drawn: number;
  mean_damage_dealt: number;
  expected_setup_turns?: number;
  win_turn_histogram?: Record<string, number>;
  pct_win_before_setup_turns?: number;
  p25_win_turn?: number | null;
  pct_abrupt_wins?: number;
  audit?: BracketAudit | null;
  advisories?: BracketAdvisory[];
  advisory_warnings?: string[];
  bracket_overview?: string;
  criteria_report?: BracketCriterionResult[];
}

export interface PodSimulationReport {
  games: number;
  max_turns: number;
  draws: number;
  median_game_length: number;
  bracket: number;
  bracket_label: string;
  bracket_overview?: string;
  seats: PodSeatReport[];
}

export interface PodSeatComparison {
  removed_from_a: string[];
  added_in_b: string[];
  unchanged_count: number;
  total_swaps: number;
  win_rate_delta: number;
  median_win_turn_delta: number | null;
  survival_delta: number;
  counterwars_won_delta: number;
}

export interface PodResultPayload {
  mode: 'pod';
  bracket: number;
  bracket_label: string;
  games: number;
  max_turns: number;
  seed: number;
  pod_a: PodSimulationReport;
  pod_b: PodSimulationReport | null;
  seat_1_comparison: PodSeatComparison | null;
}

export const DEFAULT_TURNS_BY_BRACKET: Record<number, number> = {
  1: 16,
  2: 15,
  3: 12,
  4: 10,
  5: 8,
};

export interface SavedSimPrefs {
  mode?: 'single' | 'pod';
  deckA: string;
  deckB: string;
  enableB: boolean;
  bracket: string;
  runs: string;
  turns?: string;
  turnsCustom?: boolean;
  goal: string;
  mustKeep: string;
  constraints: string;
  oppSpeed: string;
  cmdrDisrupt: string;
  seed: string;
  podSeat2Preset?: string;
  podSeat3Preset?: string;
  podSeat4Preset?: string;
  podSeat2Text?: string;
  podSeat3Text?: string;
  podSeat4Text?: string;
}
