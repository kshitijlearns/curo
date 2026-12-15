// Records a practice take in the browser.
//
// Audio: the microphone through MediaRecorder, decoded and resampled here to 16 kHz mono
// 16-bit PCM WAV, the only format CURO's API measures. Video, only when the creator turns
// the camera on: MediaPipe Face Landmarker runs on the frames in this tab and keeps only
// a few numbers (face in frame, centred, size, looking at the lens, light). No video
// frame and no face data leaves the browser; only those numbers go with the take.

const TASKS_VISION = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14";
const FACE_MODEL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task";
const MAX_SECONDS = 180;

/** Encode mono float samples as 16-bit PCM WAV. */
export function encodeWav(samples, sampleRate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const text = (offset, s) => { for (let i = 0; i < s.length; i += 1) view.setUint8(offset + i, s.charCodeAt(i)); };
  text(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i += 1) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}

/** Summarise per-frame face readings into the numbers the API accepts. */
export function summariseFrames(frames) {
  const n = frames.length;
  if (!n) return null;
  const withFace = frames.filter((f) => f.face);
  const ratio = (xs) => (n ? xs.length / n : 0);
  const mean = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0);
  const bright = frames.map((f) => f.brightness);
  const bMean = mean(bright);
  const bStd = Math.sqrt(mean(bright.map((b) => (b - bMean) ** 2)));
  return {
    frames_analysed: n,
    face_present_ratio: ratio(withFace),
    centered_ratio: ratio(withFace.filter((f) => f.centered)),
    face_height_ratio: mean(withFace.map((f) => f.height)),
    gaze_at_camera_ratio: ratio(withFace.filter((f) => f.gaze)),
    brightness_mean: bMean,
    brightness_std: bStd,
  };
}

/** One frame's readings from Face Landmarker's normalised landmarks. */
export function readFace(landmarks) {
  if (!landmarks) return { face: false };
  let minX = 1, maxX = 0, minY = 1, maxY = 0;
  for (const p of landmarks) {
    minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
    minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y);
  }
  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  // Iris centre against the eye corners (left eye 33/133, iris 468; right eye 362/263,
  // iris 473): near the middle means looking at the lens. Approximate, and only a proxy.
  let gaze = false;
  if (landmarks.length > 473) {
    const pos = (iris, a, b) => (landmarks[iris].x - landmarks[a].x) / ((landmarks[b].x - landmarks[a].x) || 1e-6);
    const l = pos(468, 33, 133);
    const r = pos(473, 362, 263);
    gaze = Math.abs(l - 0.5) < 0.15 && Math.abs(r - 0.5) < 0.15;
  }
  return {
    face: true,
    centered: Math.abs(cx - 0.5) < 0.15 && Math.abs(cy - 0.45) < 0.2,
    height: Math.max(0, Math.min(1, maxY - minY)),
    gaze,
  };
}

function brightnessOf(video, canvas) {
  const w = 64, h = 36;
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(video, 0, 0, w, h);
  const d = ctx.getImageData(0, 0, w, h).data;
  let sum = 0;
  for (let i = 0; i < d.length; i += 4) sum += 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
  return sum / (d.length / 4);
}

/** A take in progress: start(), then stop() for {wav, seconds, visual, notes}. */
export class TakeRecorder {
  constructor({ camera = false, videoEl = null } = {}) {
    this.camera = camera;
    this.videoEl = videoEl;
    this.frames = [];
    this.notes = [];
  }

  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: this.camera });
    const audioOnly = new MediaStream(this.stream.getAudioTracks());
    this.chunks = [];
    this.recorder = new MediaRecorder(audioOnly);
    this.recorder.ondataavailable = (e) => { if (e.data.size) this.chunks.push(e.data); };
    this.recorder.start();
    this.started = performance.now();
    this.timer = setTimeout(() => this.stop(), MAX_SECONDS * 1000);
    if (this.camera && this.videoEl) {
      this.videoEl.srcObject = this.stream;
      await this.videoEl.play().catch(() => {});
      this._startFaceTracking();
    }
  }

  async _startFaceTracking() {
    const canvas = document.createElement("canvas");
    let landmarker = null;
    try {
      const vision = await import(`${TASKS_VISION}/vision_bundle.mjs`);
      const fileset = await vision.FilesetResolver.forVisionTasks(`${TASKS_VISION}/wasm`);
      landmarker = await vision.FaceLandmarker.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: FACE_MODEL },
        runningMode: "VIDEO",
        numFaces: 1,
      });
    } catch (e) {
      console.warn("Face tracking could not load", e);
      this.notes.push("Face tracking could not load in this browser, so framing and gaze were not measured; light still was.");
    }
    const tick = () => {
      if (!this.recorder || this.recorder.state !== "recording") return;
      const v = this.videoEl;
      if (v.readyState >= 2) {
        const frame = landmarker
          ? readFace(landmarker.detectForVideo(v, performance.now()).faceLandmarks?.[0])
          : { face: false };
        frame.brightness = brightnessOf(v, canvas);
        if (landmarker) this.frames.push(frame);
        else this.frames.push({ face: false, brightness: frame.brightness, noTracker: true });
      }
      this.frameTimer = setTimeout(tick, 250);
    };
    tick();
  }

  async stop() {
    clearTimeout(this.timer);
    clearTimeout(this.frameTimer);
    if (!this.recorder || this.recorder.state === "inactive") return this.result;
    const done = new Promise((resolve) => { this.recorder.onstop = resolve; });
    this.recorder.stop();
    await done;
    this.stream.getTracks().forEach((t) => t.stop());
    if (this.videoEl) this.videoEl.srcObject = null;
    const blob = new Blob(this.chunks, { type: this.recorder.mimeType });
    const ctx = new AudioContext();
    const decoded = await ctx.decodeAudioData(await blob.arrayBuffer());
    await ctx.close();
    const rate = 16000;
    const offline = new OfflineAudioContext(1, Math.ceil(decoded.duration * rate), rate);
    const src = offline.createBufferSource();
    src.buffer = decoded;
    src.connect(offline.destination);
    src.start();
    const rendered = await offline.startRendering();
    let visual = null;
    if (this.frames.length && !this.frames[0].noTracker) visual = summariseFrames(this.frames);
    else if (this.frames.length) {
      const s = summariseFrames(this.frames);
      visual = { frames_analysed: s.frames_analysed, brightness_mean: s.brightness_mean, brightness_std: s.brightness_std };
    }
    this.result = {
      wav: encodeWav(rendered.getChannelData(0), rate),
      seconds: decoded.duration,
      visual,
      notes: this.notes,
    };
    return this.result;
  }
}
