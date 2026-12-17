// Stage 1A tuning, in one place. Every value here is PROPOSED: a starting
// point from the Master Experience (Part 2, "Proposed motion settings for the
// first comparison") or a local guess, never a measurement. Real phones need
// tuning: change a number here and every module reads it. Measurements live in
// orb-hold.md beside these values; a value becomes measured only there.
export const HOLD={
  status:'proposed',
  tilt:{
    // Master 2: ignore about 0.4° of tremor, ease into full travel near 10–12°.
    deadDeg:.4,maxDeg:11,
    // Master 1: neutral pose at entry. No drift recentring (Infinity); recentre
    // happens on rotation, on return from background and on request.
    recentreS:Infinity,
    // Master 4: frame-time-aware damping, about a 70 ms time constant.
    smoothMs:70,
    // Master 2: foremost glyphs shift 0.6% of screen width; compare 0.3/0.6/1.0.
    shift:.006,shifts:[.003,.006,.01],
    // Local guess: distant dust drifts opposite at this fraction of the front shift.
    dust:-.35,
    // Desktop pointer fallback: the window edge counts as full tilt.
    pointerGain:1
  },
  // Master 5: 2.5D layers at full tilt, in pixels on a 1080-wide canvas.
  layers:{front:6,middle:2,dust:-2,canvas:1080},
  // Master 5: 8–12 distinct character poses per second; 10 picked. A baked
  // cycle is this many poses long (local guess), cached by character and action.
  poses:{fps:10,cycle:24,cacheMax:96},
  // Jelly glyph rendering (local guesses). The physics constants come from the
  // owner's board; these only say how a displacement reads in glyph light.
  jelly:{dent:.042,dentRadius:.2,light:.35,heave:1.5},
  // Master 2 (interaction 2): one small tap when the skin snaps back.
  haptic:{tickMs:10},
  // Interaction 3: the morph budget is 600 ms or less (v1 Phase 1).
  trail:{flightMs:560,minPoints:3,minSize:.18},
  // Interaction 18 springs (local guesses).
  cards:{stiffness:180,damping:16,coupling:.35,keyStep:18,tugPx:36},
  // Step down under sustained pressure, recover when stable (Master Part 1).
  governor:{budgetMs:1000/60,slowShare:.25,windowFrames:90,stepDownMs:1500,recoverMs:4000}
}
