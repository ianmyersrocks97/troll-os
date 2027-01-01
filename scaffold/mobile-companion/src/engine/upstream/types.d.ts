declare module './body.mjs' {
  export function model3DShape(entry: any, tall: number, count?: number): any;
  export function formShape(form: any, tall: number): any;
  export function blobShape(tall: number, seed: number): any;
  export function ringShape(s: any, seed: number, preview?: any): any;
  export function windowShape(W: number, H: number, page: string, unit: number): any;
  export function createGenieBody(opts: {
    canvas: HTMLCanvasElement;
    lean?: boolean;
    calm?: () => boolean;
  }): {
    readonly unit: number;
    readonly symbolsEnabled: boolean;
    readonly style: any;
    readonly rippling: boolean;
    size(): void;
    setSymbolsEnabled(on: boolean): void;
    setStyle(value: any): void;
    ink(): void;
    become(shape: any): void;
    stir(k?: number): void;
    draw(dt: number, pose: any): void;
  };
}

declare module './morph3d.mjs' {
  export interface Model3DEntry {
    id: string;
    name: string;
    category: string;
    source?: string;
    locomotion: string;
    aspect?: number;
    faceAnchor: { x: number; y: number; z: number; w: number; h: number };
    pts: string;
  }
  export const repertoire: {
    get(id: string): Model3DEntry | null;
    list(): Model3DEntry[];
    byCategory(cat: string): Model3DEntry[];
    next(id?: string | null, cat?: string): Model3DEntry | null;
    points(id: string): Float32Array;
    register(input: any, meta?: any): Model3DEntry;
  };
  export function createMorph3DState(entry?: Model3DEntry | null): any;
  export function setMorph3D(state: any, entry: Model3DEntry | null): any;
  export function stepMorph3D(state: any, dt: number, calm?: boolean, progress?: number): any;
  export function surfacePoints(entry: Model3DEntry): Float32Array;
}

declare module './faces.mjs' {
  export const FACES: Readonly<Record<string, string>>;
  export function createAsciiFaceController(opts?: { rng?: () => number }): {
    rest(mood: string): void;
    flash(mood: string, secs?: number): void;
    talk(on: boolean): void;
    stare(on: boolean): void;
    readonly mood: string;
    readonly expression: { mood: string; blinking: boolean; mouthOpen: boolean };
    readonly loud: boolean;
    readonly text: string;
    update(dt: number): void;
  };
}

declare module './pantheon-styles.mjs' {
  export interface MorphEntityStyle {
    id: string;
    entityId: string;
    name: string;
    shades: readonly string[];
    glyphs: string;
    glowColor: string;
    faceBg: string;
    faceFg: string;
    faceGlow: string;
    fpsCap: number;
    snapPx: number;
    spikeAmp: number;
    waveAmp: number;
    rgbSplit: number;
    blockGrid: boolean;
    wireframe: boolean;
    paperWash: boolean;
    palette: readonly string[];
  }
  export interface PantheonRoom {
    presetId: string;
    room: number;
    roomCode: string;
    name: string;
    layoutMode: string;
    trackA: { id: string; shaderId: string; name: string; lookId: string; cssFilter: string };
    trackB: { id: string; name: string; tokens: Record<string, string> };
    morphEntity: MorphEntityStyle;
  }
  export const TRACK_A_STYLES: readonly any[];
  export const TRACK_B_SKINS: readonly any[];
  export const MORPH_ENTITIES: readonly MorphEntityStyle[];
  export const PANTHEON_ROOMS: readonly PantheonRoom[];
  export function entityStyle(value: any): MorphEntityStyle | null;
}

declare module './style-ripple.mjs' {
  export const RIPPLE_MOTIFS: readonly any[];
  export function rippleMotifFor(style: any): any;
  export function createStyleRippleState(opts?: { duration?: number }): any;
  export function paintRippleFrontier(ctx: CanvasRenderingContext2D, state: any, w: number, h: number, opts?: any): void;
}

declare module './wisp.mjs' {
  export function paintWisp(
    g: CanvasRenderingContext2D,
    x: number,
    y: number,
    w: number,
    h: number,
    opts: { time: number; look: [number, number]; mood: any; stir: number; calm: boolean },
  ): void;
}
