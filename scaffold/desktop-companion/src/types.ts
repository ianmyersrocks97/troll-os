export interface Vec2 {
  x: number;
  y: number;
}

export interface ViewportBounds {
  width: number;
  height: number;
}

export interface WindowLedge {
  id: number;
  x: number;
  y: number;
  width: number;
  height: number;
  title: string;
}

export interface CursorSample {
  x: number;
  y: number;
  vx: number;
  vy: number;
  buttonDown: boolean;
}

export type MoodPresetId =
  | "ocean"
  | "berry"
  | "lime"
  | "peach"
  | "indigo"
  | "cre_ink"
  | "aud_crt"
  | "sec_bayer"
  | "bkp_origami"
  | "arc_ps1"
  | "ops_blocks"
  | "fab_clay"
  | "vid_pixel"
  | "dev_ascii"
  | "doc_watercolor"
  | "fin_hatch"
  | "lor_gouache"
  | "fld_knit";

export type RippleMotifId =
  | "ascii"
  | "cel_ink"
  | "crt_scan"
  | "bayer_dots"
  | "origami_fold"
  | "ps1_poly"
  | "toy_blocks"
  | "clay_sculpt"
  | "depth_pixel"
  | "watercolor_wash"
  | "ink_hatch"
  | "gouache_dab"
  | "knit_yarn";

export interface MoodPalette {
  id: MoodPresetId;
  label: string;
  motif: RippleMotifId;
  light: [number, number, number];
  mid: [number, number, number];
  dark: [number, number, number];
}

export interface RuntimeConfig {
  calmMode: boolean;
  sleeping: boolean;
  mischiefEnabled: boolean;
  keystrokeCadenceEnabled: boolean;
  moodPreset: MoodPresetId;
}

export interface CoordinatorStatus {
  connected: boolean;
  stopped: boolean;
  activeJobs: number;
  baseUrl: string | null;
  launchUrl: string | null;
  summary: string;
}

export type AutonomousState =
  | "WANDER"
  | "PERCH_WINDOW"
  | "CLIMB_EDGE"
  | "CHASE_CURSOR"
  | "SLEEP_PUDDLE"
  | "MISCHIEF";

export type TrollyMode =
  | AutonomousState
  | "DRAGGED"
  | "FLUNG"
  | "PETTED"
  | "STARTLED";

export type SurfaceContact = "none" | "floor" | "ceiling" | "left" | "right" | "ledge";

export interface BlobNode {
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  baseAngle: number;
  orbitDist: number;
  phase: number;
}

export interface Droplet {
  id: number;
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  age: number;
  remergeDelay: number;
}

export interface SlimeMark {
  id: number;
  x: number;
  y: number;
  radius: number;
  alpha: number;
}

export interface TrollyStats {
  energy: number;
  curiosity: number;
  affection: number;
}

export interface RenderPalette {
  light: string;
  mid: string;
  dark: string;
}

export interface BehaviorDirective {
  mode: TrollyMode;
  autonomousState: AutonomousState;
  moveForce: Vec2;
  preferCling: boolean;
  sleepFactor: number;
  warmShift: number;
  startleFactor: number;
  wantsCursorNudge: Vec2 | null;
  leaveSlimeTrail: boolean;
  expression: "neutral" | "happy" | "startled" | "sleepy" | "mischief" | "whee";
  stats: TrollyStats;
}
