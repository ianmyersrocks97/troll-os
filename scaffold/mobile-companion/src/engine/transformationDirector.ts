import { repertoire } from './upstream/morph3d.mjs';
import { PANTHEON_ROOMS, MORPH_ENTITIES } from './upstream/pantheon-styles.mjs';
import genieForms from './upstream/genie-forms.json';
import type { PostShaderId } from './goo/sdfGooRenderer';

export interface Model3DEntry {
  id: string;
  name: string;
  category: string;
  locomotion: string;
  faceAnchor: { x: number; y: number; z: number; w: number; h: number };
  pts: string;
}

export type VisualEngineMode = 'morph3d' | 'form2d' | 'goo' | 'wisp' | 'blob';

export type ConversationPhase =
  | 'idle'
  | 'listening'
  | 'thinking'
  | 'speaking'
  | 'researching'
  | 'pc_working'
  | 'awaiting_approval'
  | 'celebrating'
  | 'stopped';

export interface VisualCue {
  engine: VisualEngineMode;
  model3dId: string | null;
  form2dId: string | null;
  pantheonStyleId: string;       // 'default' or MORPH_ENTITIES[i].id
  postShader: PostShaderId;
  mood: string;                  // FACES key
  reason: string;
  holdLocked: boolean;           // true when user manually picked a shape
}

interface KeywordRule {
  pattern: RegExp;
  engine: VisualEngineMode;
  model3dId?: string;
  form2dId?: string;
  pantheonStyleId?: string;
  postShader?: PostShaderId;
  mood?: string;
}

const STYLE_TO_SHADER: Record<string, PostShaderId> = {
  default: 'standard',
  magnetic_ferrofluid: 'cel_ink_outline',
  oscilloscope_mercury: 'crt_phosphor',
  encrypted_ascii_swarm: 'bayer_halftone',
  origami_folder: 'torn_paper',
  low_poly_glitch_blob: 'ps1_psx',
  snapping_block_swarm: 'toy_block_voxel',
  stepped_clay: 'stopmotion_miniature',
  chroma_key_gel: 'depth_pixelization',
  cursor_wireframe: 'ascii_matrix',
  bleeding_ink_wash: 'watercolor',
  graphite_dust: 'ink_crosshatch',
  living_paint_dab: 'gouache_oil',
  braided_cord: 'multi_gauge_knit',
};

const CONTEXT_RULES: KeywordRule[] = [
  { pattern: /\b(research|search|look up|find out|investigate|check online|deep dive)\b/i, engine: 'morph3d', model3dId: 'hermes', pantheonStyleId: 'encrypted_ascii_swarm', postShader: 'bayer_halftone', mood: 'cool' },
  { pattern: /\b(code|debug|build|compile|script|terminal|git|repo|software)\b/i, engine: 'morph3d', model3dId: 'hephaestus', pantheonStyleId: 'cursor_wireframe', postShader: 'ascii_matrix', mood: 'grin' },
  { pattern: /\b(music|song|audio|beat|sound|melody|podcast|sing)\b/i, engine: 'morph3d', model3dId: 'item_apollo_lyre', pantheonStyleId: 'oscilloscope_mercury', postShader: 'crt_phosphor', mood: 'yay' },
  { pattern: /\b(write|note|doc|pdf|summary|letter|email|report)\b/i, engine: 'morph3d', model3dId: 'item_brigid_quill', pantheonStyleId: 'bleeding_ink_wash', postShader: 'watercolor', mood: 'happy' },
  { pattern: /\b(money|budget|finance|ledger|math|stats|spreadsheet|tax)\b/i, engine: 'morph3d', model3dId: 'item_anubis_scales', pantheonStyleId: 'graphite_dust', postShader: 'ink_crosshatch', mood: 'cool' },
  { pattern: /\b(security|lock|vault|password|protect|shield|stop|encrypt)\b/i, engine: 'morph3d', model3dId: 'item_cerberus_padlock', pantheonStyleId: 'encrypted_ascii_swarm', postShader: 'bayer_halftone', mood: 'effort' },
  { pattern: /\b(art|paint|draw|design|creative|sketch|color)\b/i, engine: 'morph3d', model3dId: 'apollo', pantheonStyleId: 'living_paint_dab', postShader: 'gouache_oil', mood: 'love' },
  { pattern: /\b(3d|sculpt|clay|model|mesh|print|fabricate)\b/i, engine: 'morph3d', model3dId: 'coach-clay', pantheonStyleId: 'stepped_clay', postShader: 'stopmotion_miniature', mood: 'proud' },
  { pattern: /\b(game|play|arcade|boss|monster|kraken|dragon)\b/i, engine: 'morph3d', model3dId: 'kraken', pantheonStyleId: 'low_poly_glitch_blob', postShader: 'ps1_psx', mood: 'cheeky' },
  { pattern: /\b(backup|archive|paper|origami|fold)\b/i, engine: 'morph3d', model3dId: 'toy-airplane', pantheonStyleId: 'origami_folder', postShader: 'torn_paper', mood: 'happy' },
  { pattern: /\b(sleep|tired|nap|goodnight|rest)\b/i, engine: 'form2d', form2dId: 'genie-snooze', pantheonStyleId: 'bleeding_ink_wash', postShader: 'watercolor', mood: 'sleep' },
  { pattern: /\b(love|thank|awesome|sweet|hug|cute)\b/i, engine: 'form2d', form2dId: 'genie-love', pantheonStyleId: 'living_paint_dab', postShader: 'gouache_oil', mood: 'love' },
  { pattern: /\b(confused|huh|what\?|don't know|unsure|weird)\b/i, engine: 'form2d', form2dId: 'genie-confusion', pantheonStyleId: 'chroma_key_gel', postShader: 'depth_pixelization', mood: 'dizzy' },
];

const EXPLICIT_STYLE_PATTERNS: Array<{ re: RegExp; styleId: string }> = [
  { re: /\b(ferrofluid|ink|cel|brutal)\b/i, styleId: 'magnetic_ferrofluid' },
  { re: /\b(crt|mercury|oscilloscope|phosphor)\b/i, styleId: 'oscilloscope_mercury' },
  { re: /\b(bayer|cipher|matrix|hacker|encrypted)\b/i, styleId: 'encrypted_ascii_swarm' },
  { re: /\b(origami|paper|torn)\b/i, styleId: 'origami_folder' },
  { re: /\b(ps1|psx|glitch|low[- ]?poly|retro)\b/i, styleId: 'low_poly_glitch_blob' },
  { re: /\b(block|voxel|brick|toy)\b/i, styleId: 'snapping_block_swarm' },
  { re: /\b(clay|claymation|stop[- ]?motion)\b/i, styleId: 'stepped_clay' },
  { re: /\b(pixel|gel|chroma)\b/i, styleId: 'chroma_key_gel' },
  { re: /\b(wireframe|ascii|terminal)\b/i, styleId: 'cursor_wireframe' },
  { re: /\b(watercolor|wash)\b/i, styleId: 'bleeding_ink_wash' },
  { re: /\b(graphite|pencil|hatch|crosshatch)\b/i, styleId: 'graphite_dust' },
  { re: /\b(gouache|paint|oil|dab)\b/i, styleId: 'living_paint_dab' },
  { re: /\b(knit|yarn|cord|crochet|woven)\b/i, styleId: 'braided_cord' },
];

const FORM2D_SET = new Set((genieForms as Array<{ id: string }>).map((f) => f.id));

/**
 * Orchestrates Trollie's complete transformative repertoire:
 * - 251 baked 3D models (morph3d.mjs / repertoire-3d.json)
 * - 40 traced 2D forms (genie-forms.json)
 * - Soft-body WebGL2 SDF Goo (D:/Repos/trolly)
 * - Vector curve Wisp spirit (wisp.mjs)
 * - 13 Pantheon visual styles + post-processing shaders + dual-wave ripples
 */
export class TransformationDirector {
  private cue: VisualCue = {
    engine: 'goo',
    model3dId: null,
    form2dId: null,
    pantheonStyleId: 'default',
    postShader: 'standard',
    mood: 'happy',
    reason: 'boot',
    holdLocked: false,
  };

  private phase: ConversationPhase = 'idle';
  private allModels: Model3DEntry[];
  private listeners = new Set<(cue: VisualCue, phase: ConversationPhase) => void>();

  constructor() {
    this.allModels = repertoire.list();
  }

  public get current(): VisualCue {
    return { ...this.cue };
  }

  public get currentPhase(): ConversationPhase {
    return this.phase;
  }

  public get modelCount(): number {
    return this.allModels.length;
  }

  public get form2dCount(): number {
    return FORM2D_SET.size;
  }

  public get styleCount(): number {
    return MORPH_ENTITIES.length;
  }

  public subscribe(fn: (cue: VisualCue, phase: ConversationPhase) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  private emit(): void {
    const snap = this.current;
    for (const fn of this.listeners) fn(snap, this.phase);
  }

  private cueEquals(a: VisualCue, b: VisualCue): boolean {
    return (
      a.engine === b.engine &&
      a.model3dId === b.model3dId &&
      a.form2dId === b.form2dId &&
      a.pantheonStyleId === b.pantheonStyleId &&
      a.postShader === b.postShader &&
      a.mood === b.mood &&
      a.holdLocked === b.holdLocked
    );
  }

  public nextForm2D(): VisualCue {
    const list = (genieForms as Array<{ id: string }>).map((f) => f.id);
    const idx = this.cue.form2dId ? list.indexOf(this.cue.form2dId) : -1;
    const nextId = list[(idx + 1) % list.length];
    return this.setEngineMode('form2d', { form2dId: nextId, hold: true, reason: `cycle:form2d:${nextId}` });
  }

  public shaderForStyle(styleId: string): PostShaderId {
    return STYLE_TO_SHADER[styleId] ?? 'standard';
  }

  public setEngineMode(engine: VisualEngineMode, opts?: { model3dId?: string; form2dId?: string; hold?: boolean; reason?: string }): VisualCue {
    let model3dId = opts?.model3dId ?? this.cue.model3dId;
    let form2dId = opts?.form2dId ?? this.cue.form2dId;

    if (engine === 'morph3d') {
      const target = (model3dId && repertoire.get(model3dId)) || repertoire.get('genie') || this.allModels[0];
      model3dId = target?.id ?? null;
      form2dId = null;
    } else if (engine === 'form2d') {
      form2dId = form2dId && FORM2D_SET.has(form2dId) ? form2dId : 'genie-classic';
      model3dId = null;
    } else {
      model3dId = null;
      form2dId = null;
    }

    this.cue = {
      ...this.cue,
      engine,
      model3dId,
      form2dId,
      holdLocked: opts?.hold ?? true,
      reason: opts?.reason ?? `manual:${engine}`,
    };
    this.emit();
    return this.current;
  }

  public setPantheonStyle(styleId: string, reason = 'manual:style'): VisualCue {
    const valid = styleId === 'default' || MORPH_ENTITIES.some((e) => e.id === styleId);
    const nextStyle = valid ? styleId : 'default';
    this.cue = {
      ...this.cue,
      pantheonStyleId: nextStyle,
      postShader: this.shaderForStyle(nextStyle),
      reason,
    };
    this.emit();
    return this.current;
  }

  public setPostShader(shader: PostShaderId, reason = 'manual:shader'): VisualCue {
    this.cue = { ...this.cue, postShader: shader, reason };
    this.emit();
    return this.current;
  }

  public cyclePantheonRoom(): VisualCue {
    const idx = PANTHEON_ROOMS.findIndex((r) => r.morphEntity.id === this.cue.pantheonStyleId);
    const nextRoom = PANTHEON_ROOMS[(idx + 1) % PANTHEON_ROOMS.length];
    return this.setPantheonStyle(nextRoom.morphEntity.id, `room:${nextRoom.roomCode}`);
  }

  public morphToModel(id: string, opts?: { hold?: boolean; mood?: string; reason?: string }): VisualCue | null {
    const entry = repertoire.get(id);
    if (!entry) return null;
    this.cue = {
      ...this.cue,
      engine: 'morph3d',
      model3dId: entry.id,
      form2dId: null,
      mood: opts?.mood ?? this.cue.mood,
      holdLocked: opts?.hold ?? true,
      reason: opts?.reason ?? `model:${entry.id}`,
    };
    this.emit();
    return this.current;
  }

  public morphNextModel(category?: string): VisualCue {
    const next = repertoire.next(this.cue.model3dId, category);
    if (!next) return this.current;
    return this.morphToModel(next.id, { hold: true, reason: `cycle:${category ?? 'all'}` }) ?? this.current;
  }

  public morphRandomModel(category?: string, rng: () => number = Math.random): VisualCue {
    const pool = category ? repertoire.byCategory(category) : this.allModels;
    if (!pool.length) return this.current;
    const picked = pool[Math.floor(rng() * pool.length)];
    return this.morphToModel(picked.id, { hold: true, reason: `random:${picked.id}` }) ?? this.current;
  }

  public setPhase(phase: ConversationPhase, detail?: { text?: string; toolForm?: string }): VisualCue {
    const prevPhase = this.phase;
    const prevCue = this.cue;
    this.phase = phase;
    if (phase === 'stopped') {
      this.cue = {
        ...this.cue,
        engine: 'morph3d',
        model3dId: repertoire.get('item_athena_shield') ? 'item_athena_shield' : 'genie',
        form2dId: null,
        pantheonStyleId: 'magnetic_ferrofluid',
        postShader: 'cel_ink_outline',
        mood: 'angry',
        holdLocked: false,
        reason: 'phase:stopped',
      };
      if (prevPhase !== phase || !this.cueEquals(prevCue, this.cue)) this.emit();
      return this.current;
    }

    if (phase === 'researching' || phase === 'pc_working') {
      const toolMap: Record<string, string> = {
        lens: 'hermes',
        anvil: 'hephaestus',
        desk: 'item_brigid_quill',
        lyre: 'item_apollo_lyre',
        scale: 'item_anubis_scales',
        chest: 'item_gaia_drive',
        hammer: 'daedalus',
        bench: 'athena',
      };
      const targetId =
        (detail?.toolForm && toolMap[detail.toolForm]) ||
        (phase === 'researching' ? 'hermes' : 'item_genie_lamp');
      const styleId = phase === 'researching' ? 'encrypted_ascii_swarm' : 'oscilloscope_mercury';
      this.cue = {
        ...this.cue,
        engine: 'morph3d',
        model3dId: repertoire.get(targetId) ? targetId : 'genie',
        form2dId: null,
        pantheonStyleId: styleId,
        postShader: this.shaderForStyle(styleId),
        mood: 'cool',
        holdLocked: false,
        reason: `phase:${phase}`,
      };
      if (prevPhase !== phase || !this.cueEquals(prevCue, this.cue)) this.emit();
      return this.current;
    }

    if (phase === 'awaiting_approval') {
      this.cue = {
        ...this.cue,
        engine: 'morph3d',
        model3dId: repertoire.get('item_anubis_scales') ? 'item_anubis_scales' : 'genie',
        form2dId: null,
        pantheonStyleId: 'living_paint_dab',
        postShader: 'gouache_oil',
        mood: 'unsure',
        holdLocked: false,
        reason: 'phase:awaiting_approval',
      };
      if (prevPhase !== phase || !this.cueEquals(prevCue, this.cue)) this.emit();
      return this.current;
    }

    if (phase === 'celebrating') {
      this.cue = {
        ...this.cue,
        engine: 'form2d',
        model3dId: null,
        form2dId: 'genie-joy',
        mood: 'yay',
        holdLocked: false,
        reason: 'phase:celebrating',
      };
      if (prevPhase !== phase || !this.cueEquals(prevCue, this.cue)) this.emit();
      return this.current;
    }

    if (phase === 'thinking' && !this.cue.holdLocked) {
      this.cue = {
        ...this.cue,
        engine: 'morph3d',
        model3dId: repertoire.get('item_genie_lamp') ? 'item_genie_lamp' : 'genie',
        form2dId: null,
        mood: 'unsure',
        reason: 'phase:thinking',
      };
      if (prevPhase !== phase || !this.cueEquals(prevCue, this.cue)) this.emit();
      return this.current;
    }

    if (phase === 'listening') {
      this.cue = { ...this.cue, mood: 'happy', reason: 'phase:listening' };
      if (prevPhase !== phase || !this.cueEquals(prevCue, this.cue)) this.emit();
      return this.current;
    }

    if (phase === 'speaking') {
      this.cue = { ...this.cue, mood: 'grin', reason: 'phase:speaking' };
      if (prevPhase !== phase || !this.cueEquals(prevCue, this.cue)) this.emit();
      return this.current;
    }

    if (phase === 'idle' && !this.cue.holdLocked) {
      this.cue = { ...this.cue, mood: 'happy', reason: 'phase:idle' };
      if (prevPhase !== phase || !this.cueEquals(prevCue, this.cue)) this.emit();
    } else if (prevPhase !== phase) {
      this.emit();
    }
    return this.current;
  }

  /**
   * Inspects spoken text (from user or Trollie) to trigger organic shape & style shifts.
   * Supports explicit transformation commands ("turn into a dragon", "switch to origami",
   * "goo mode", "wisp mode") AND implicit conversational mood/context shifts.
   */
  public reactToUtterance(text: string): VisualCue | null {
    const clean = text.trim();
    if (!clean) return null;

    // 1. Explicit engine switches
    if (/\b(goo|blob|slime|putty)\s*(mode|form|body)?\b/i.test(clean) && /\b(turn|switch|go|be|become|back)\b/i.test(clean)) {
      return this.setEngineMode('goo', { hold: true, reason: 'voice:goo' });
    }
    if (/\b(wisp|spirit|ghost)\s*(mode|form|body)?\b/i.test(clean) && /\b(turn|switch|go|be|become)\b/i.test(clean)) {
      return this.setEngineMode('wisp', { hold: true, reason: 'voice:wisp' });
    }

    // 2. Explicit 3D model morph ("transform into zeus", "turn into a dragon / kraken / airplane")
    const morphCmd = clean.match(/\b(?:transform|morph|turn|shape[- ]?shift|become|be)\s+(?:into\s+)?(?:a\s+|an\s+|the\s+)?([a-z0-9 _-]{2,28})/i);
    if (morphCmd) {
      const query = morphCmd[1].trim().toLowerCase().replace(/\s+/g, '-');
      const exact = this.allModels.find(
        (m) =>
          m.id.toLowerCase() === query ||
          m.id.toLowerCase().endsWith('-' + query) ||
          m.id.toLowerCase().endsWith('_' + query) ||
          m.name.toLowerCase() === morphCmd[1].trim().toLowerCase() ||
          m.name.toLowerCase().includes(morphCmd[1].trim().toLowerCase()),
      );
      if (exact) {
        return this.morphToModel(exact.id, { hold: true, mood: 'yay', reason: `voice:morph:${exact.id}` });
      }
      const f2d = (genieForms as Array<{ id: string }>).find((f) => f.id.includes(query));
      if (f2d) {
        return this.setEngineMode('form2d', { form2dId: f2d.id, hold: true, reason: `voice:form2d:${f2d.id}` });
      }
    }

    // 3. Explicit Pantheon style switches ("switch to origami style", "try CRT look")
    if (/\b(style|look|theme|shader|mode|filter|vibe)\b/i.test(clean)) {
      for (const sp of EXPLICIT_STYLE_PATTERNS) {
        if (sp.re.test(clean)) {
          return this.setPantheonStyle(sp.styleId, `voice:style:${sp.styleId}`);
        }
      }
    }

    // 4. Implicit contextual transformations (only when user hasn't manually locked a specific shape)
    if (!this.cue.holdLocked) {
      for (const rule of CONTEXT_RULES) {
        if (rule.pattern.test(clean)) {
          const styleId = rule.pantheonStyleId ?? this.cue.pantheonStyleId;
          this.cue = {
            ...this.cue,
            engine: rule.engine,
            model3dId: rule.model3dId && repertoire.get(rule.model3dId) ? rule.model3dId : null,
            form2dId: rule.form2dId && FORM2D_SET.has(rule.form2dId) ? rule.form2dId : null,
            pantheonStyleId: styleId,
            postShader: rule.postShader ?? this.shaderForStyle(styleId),
            mood: rule.mood ?? this.cue.mood,
            reason: 'context:auto',
          };
          this.emit();
          return this.current;
        }
      }
    }

    return null;
  }

  /** Apply a structured visual cue streamed over WebRTC DataChannel or WebSocket (accepts camelCase & snake_case). */
  public applyRemoteCue(payload: {
    engine?: VisualEngineMode;
    model3dId?: string;
    model3d_id?: string;
    form2dId?: string;
    form2d_id?: string;
    pantheonStyleId?: string;
    pantheon_style_id?: string;
    postShader?: PostShaderId;
    post_shader?: PostShaderId;
    mood?: string;
    phase?: ConversationPhase;
  }): VisualCue {
    if (payload.phase) this.phase = payload.phase;
    const rawStyle = payload.pantheonStyleId ?? payload.pantheon_style_id;
    const styleId = rawStyle ?? this.cue.pantheonStyleId;
    const rawModel = payload.model3dId ?? payload.model3d_id;
    const rawForm = payload.form2dId ?? payload.form2d_id;
    const rawShader = payload.postShader ?? payload.post_shader;
    let engine = payload.engine ?? this.cue.engine;
    let model3dId = rawModel !== undefined ? rawModel : this.cue.model3dId;
    let form2dId = rawForm !== undefined ? rawForm : this.cue.form2dId;

    if (model3dId && repertoire.get(model3dId)) {
      engine = 'morph3d';
      form2dId = null;
    } else if (form2dId && FORM2D_SET.has(form2dId)) {
      engine = 'form2d';
      model3dId = null;
    }

    this.cue = {
      ...this.cue,
      engine,
      model3dId,
      form2dId,
      pantheonStyleId: styleId,
      postShader: rawShader ?? this.shaderForStyle(styleId),
      mood: payload.mood ?? this.cue.mood,
      holdLocked: false,
      reason: 'remote:datachannel',
    };
    this.emit();
    return this.current;
  }
}
