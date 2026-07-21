// Streaming mode receives several independent WAV files (one per chunk — each has its own
// RIFF header, so naive byte-concatenation would produce a file only the first chunk's worth
// of players could read). Once all chunks have arrived we decode each via the browser's own
// WAV decoder (correct-by-construction, no hand-rolled RIFF parsing) and re-encode one
// combined WAV, so streamed generations end up as a single normal history/export artifact
// exactly like a non-streamed generation.

export async function decodeToFloat32(bytes: Uint8Array, ctx: AudioContext): Promise<Float32Array> {
  const arrayBuffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
  const audioBuffer = await ctx.decodeAudioData(arrayBuffer as ArrayBuffer);
  return audioBuffer.getChannelData(0);
}

export function encodeWav(samples: Float32Array, sampleRate: number): Uint8Array {
  const bytesPerSample = 4; // 32-bit float
  const dataSize = samples.length * bytesPerSample;
  const buffer = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buffer);

  function writeString(offset: number, str: string) {
    for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
  }

  writeString(0, "RIFF");
  view.setUint32(4, 36 + dataSize, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 3, true); // IEEE float
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * bytesPerSample, true);
  view.setUint16(32, bytesPerSample, true);
  view.setUint16(34, 32, true);
  writeString(36, "data");
  view.setUint32(40, dataSize, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 4) {
    view.setFloat32(offset, samples[i], true);
  }

  return new Uint8Array(buffer);
}

export async function stitchWavChunks(chunks: Uint8Array[]): Promise<Uint8Array> {
  const ctx = new AudioContext();
  try {
    const decoded = await Promise.all(chunks.map((c) => decodeToFloat32(c, ctx)));
    const total = decoded.reduce((n, d) => n + d.length, 0);
    const merged = new Float32Array(total);
    let offset = 0;
    for (const d of decoded) {
      merged.set(d, offset);
      offset += d.length;
    }
    // decodeAudioData resampled every chunk to the context's native rate (often 44.1/48 kHz),
    // so the merged samples are at ctx.sampleRate — NOT the sidecar's original 24 kHz. Encoding
    // with the wrong rate here is what made stitched audio play at half speed. Use the real
    // decoded rate so playback pitch/tempo is correct.
    return encodeWav(merged, ctx.sampleRate);
  } finally {
    ctx.close();
  }
}
