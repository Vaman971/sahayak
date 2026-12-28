// Microphone in, speaker out. Knows nothing about the call or the page.
export const SAMPLE_RATE = 16000;
export const FRAME_MS = 20;

/** How loud a chunk of 16-bit audio is, from 0 to 1. */
export function loudness(buffer) {
  const samples = new Int16Array(buffer);
  let sum = 0;
  for (const s of samples) sum += (s / 32768) ** 2;
  const db = 10 * Math.log10(sum / samples.length + 1e-12);
  return Math.min(1, Math.max(0, (db + 50) / 40));
}

export async function openAudio({ echoCancellation, onStats }) {
  const ctx = new AudioContext({ sampleRate: SAMPLE_RATE });
  let stream;
  const close = () => {
    stream?.getTracks().forEach((t) => t.stop());
    if (ctx.state !== "closed") ctx.close();
  };
  try {
    await ctx.audioWorklet.addModule("./js/worklets/capture.js");
    await ctx.audioWorklet.addModule("./js/worklets/player.js");
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation, noiseSuppression: false, autoGainControl: false },
    });
  } catch (err) {
    close();
    throw err;
  }

  const capture = new AudioWorkletNode(ctx, "capture", {
    processorOptions: { frameSamples: (SAMPLE_RATE * FRAME_MS) / 1000 },
  });
  const mute = ctx.createGain(); // keeps capture running without playing the mic back
  mute.gain.value = 0;
  ctx.createMediaStreamSource(stream).connect(capture).connect(mute).connect(ctx.destination);

  const player = new AudioWorkletNode(ctx, "player");
  player.connect(ctx.destination);
  player.port.onmessage = ({ data }) => onStats(data);

  return {
    onFrame: (handler) => (capture.port.onmessage = ({ data }) => handler(data)),
    play: (buffer) => player.port.postMessage(buffer, [buffer]),
    clear: () => player.port.postMessage("clear"),
    close,
  };
}
