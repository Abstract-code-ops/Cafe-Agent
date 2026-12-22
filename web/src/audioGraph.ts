// Web Audio analysers that feed the spectrogram. One AudioContext per page.
let ctx: AudioContext | null = null;

export function audioContext(): AudioContext {
  ctx ??= new AudioContext();
  if (ctx.state === "suspended") void ctx.resume();
  return ctx;
}

export function makeAnalyser(c: AudioContext): AnalyserNode {
  const a = c.createAnalyser();
  a.fftSize = 2048;
  a.smoothingTimeConstant = 0.55;
  a.minDecibels = -100;
  a.maxDecibels = -30;
  return a;
}

/** An analyser listening to one MediaStreamTrack (a live mic or the agent's voice). Not routed to the speakers. */
export function analyseTrack(track: MediaStreamTrack): { analyser: AnalyserNode; stop: () => void } {
  const c = audioContext();
  const source = c.createMediaStreamSource(new MediaStream([track]));
  const analyser = makeAnalyser(c);
  source.connect(analyser);
  return { analyser, stop: () => source.disconnect() };
}

const wired = new WeakMap<HTMLMediaElement, [AnalyserNode, AnalyserNode]>();

/**
 * Split a saved call's stereo audio into its two voices: channel 0 is the customer, channel 1 the agent.
 * The element then plays through Web Audio, so this must be called once per element, from a user gesture.
 */
export function analyseStereoElement(el: HTMLMediaElement): [AnalyserNode, AnalyserNode] {
  const done = wired.get(el);
  if (done) {
    audioContext();
    return done;
  }
  const c = audioContext();
  const source = c.createMediaElementSource(el);
  source.connect(c.destination);
  const split = c.createChannelSplitter(2);
  source.connect(split);
  const pair: [AnalyserNode, AnalyserNode] = [makeAnalyser(c), makeAnalyser(c)];
  split.connect(pair[0], 0);
  split.connect(pair[1], 1);
  wired.set(el, pair);
  return pair;
}
