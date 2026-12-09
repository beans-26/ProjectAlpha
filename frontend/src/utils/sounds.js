// New-order alert sounds, synthesized with the Web Audio API (no audio files to host).
// The alert is the rising chime.

export const DEFAULT_SOUND_ID = "chime";

/** One note: a tone that starts at `at` seconds and fades out over `dur` seconds. */
function tone(ctx, { freq, at = 0, dur = 0.3, type = "sine", gain = 0.15, attack = 0.01 }) {
  const osc = ctx.createOscillator();
  const amp = ctx.createGain();
  const start = ctx.currentTime + at;
  osc.type = type;
  osc.frequency.value = freq;
  amp.gain.setValueAtTime(0.0001, start);
  amp.gain.exponentialRampToValueAtTime(gain, start + attack);
  amp.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  osc.connect(amp).connect(ctx.destination);
  osc.start(start);
  osc.stop(start + dur + 0.05);
}

export const SOUND_OPTIONS = [
  {
    id: "beeps",
    label: "Classic beeps",
    hint: "Two short beeps. Simple and clear.",
    length: 0.6,
    play(ctx) {
      tone(ctx, { freq: 880, at: 0, dur: 0.15, gain: 0.15 });
      tone(ctx, { freq: 880, at: 0.25, dur: 0.15, gain: 0.15 });
    },
  },
  {
    id: "doorbell",
    label: "Doorbell",
    hint: "Ding-dong, like a customer at the door.",
    length: 1.6,
    play(ctx) {
      tone(ctx, { freq: 659.25, at: 0, dur: 0.9, gain: 0.2 });
      tone(ctx, { freq: 523.25, at: 0.45, dur: 1.1, gain: 0.2 });
    },
  },
  {
    id: "chime",
    label: "Rising chime",
    hint: "A bright four-note run going up. Friendly.",
    length: 1.2,
    play(ctx) {
      [523.25, 659.25, 783.99, 1046.5].forEach((freq, i) =>
        tone(ctx, { freq, at: i * 0.13, dur: 0.5, type: "triangle", gain: 0.17 }),
      );
    },
  },
  {
    id: "register",
    label: "Cash register",
    hint: "A quick \"ka-ching\" for a paid order.",
    length: 1.4,
    play(ctx) {
      tone(ctx, { freq: 1318.5, at: 0, dur: 0.08, type: "square", gain: 0.08 });
      tone(ctx, { freq: 1760, at: 0.09, dur: 0.9, type: "triangle", gain: 0.16 });
      tone(ctx, { freq: 2637, at: 0.09, dur: 0.7, type: "sine", gain: 0.08 });
    },
  },
  {
    id: "bell",
    label: "Service bell",
    hint: "One ringing bell, like a counter bell.",
    length: 1.8,
    play(ctx) {
      tone(ctx, { freq: 880, at: 0, dur: 1.6, gain: 0.2 });
      tone(ctx, { freq: 2112, at: 0, dur: 1.0, gain: 0.08 });
      tone(ctx, { freq: 2640, at: 0, dur: 0.7, gain: 0.05 });
    },
  },
  {
    id: "alarm",
    label: "Loud alert",
    hint: "Three sharp alternating tones. Easy to hear in a noisy kitchen.",
    length: 1.4,
    play(ctx) {
      [0, 0.28, 0.56].forEach((at) => {
        tone(ctx, { freq: 880, at, dur: 0.13, type: "square", gain: 0.1 });
        tone(ctx, { freq: 660, at: at + 0.14, dur: 0.13, type: "square", gain: 0.1 });
      });
    },
  },
];

/** Plays the new-order alert. Browsers may block it until the page has been tapped once. */
export function playSound(id = DEFAULT_SOUND_ID) {
  try {
    const AudioCtor = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtor) return;
    const option = SOUND_OPTIONS.find((item) => item.id === id) || SOUND_OPTIONS[0];
    const ctx = new AudioCtor();
    if (ctx.state === "suspended") ctx.resume();
    option.play(ctx);
    setTimeout(() => ctx.close(), (option.length + 0.5) * 1000);
  } catch {
    // No sound is better than breaking the page.
  }
}
