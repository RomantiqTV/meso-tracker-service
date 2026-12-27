// Passes data in and out of the compiled reader. The reader and its data are downloaded with the signed-in session; nothing of them is in this file.
export async function loadReader(wasm) {
  const { instance } = await WebAssembly.instantiate(wasm, {});
  const x = instance.exports;
  const encoder = new TextEncoder(), decoder = new TextDecoder();
  const buffers = new Map();               // one reusable buffer per kind of picture

  // memory can move whenever the reader asks for more, so views are made fresh each time
  function put(name, bytes) {
    let b = buffers.get(name);
    if (!b || b.len !== bytes.length) {
      if (b) x.release(b.ptr, b.len);
      b = { ptr: x.alloc(bytes.length) >>> 0, len: bytes.length };
      buffers.set(name, b);
    }
    new Uint8Array(x.memory.buffer, b.ptr, b.len).set(bytes);
    return b.ptr;
  }
  function once(bytes, call) {
    const len = bytes.length, ptr = x.alloc(len) >>> 0;
    new Uint8Array(x.memory.buffer, ptr, len).set(bytes);
    const result = call(ptr, len);
    x.release(ptr, len);
    return result;
  }
  const text = (s, call) => once(encoder.encode(s), call);
  const output = () => new Uint8Array(x.memory.buffer, x.out_ptr() >>> 0, x.out_len() >>> 0);
  const json = () => JSON.parse(decoder.decode(output()));
  const start = (fn, bytes, what) => { const code = once(bytes, fn); if (code) throw new Error(what + " could not be loaded (" + code + ")"); };

  return {
    // ---- pickup feed and EXP bar
    initCore: bytes => start(x.core_init, bytes, "The tracker data"),
    locate: (rgba, w, h) => x.locate(put("full", rgba), w, h) === 1,
    rects: () => { x.rects(); return json(); },
    geo: () => { x.geo(); return json(); },
    frame: (feed, exp, now) => { const f = put("feed", feed), e = exp ? put("exp", exp) : 0; x.frame(f, e, now); },
    reset: () => x.reset(),
    stats: from => { x.stats(from + 1); return json(); },          // the totals, and the pickup lines from `from` on
    // ---- the second go at a line, with the recognition model
    ocrEnable: on => x.ocr_enable(on ? 1 : 0),
    ocrNext: () => {
      x.ocr_next();
      const job = json();
      if (!job) return null;
      const tensors = [];
      for (let i = 0; i < job.pictures; i++) { const width = x.ocr_tensor(job.id, i); tensors.push({ width, data: new Float32Array(output().slice().buffer) }); }
      return { id: job.id, tensors };
    },
    ocrFinish: (id, read) => { text(JSON.stringify({ id, read }), x.ocr_finish); return json(); },
    itemNames: () => { x.item_names(); return json(); },
    setAliases: map => text(JSON.stringify(map), x.set_aliases),
    setDrops: names => text(JSON.stringify(names), x.set_drops),
    // ---- potions, map name, drops, prices
    initHud: bytes => start(x.hud_init, bytes, "The item data"),
    configure: settings => text(JSON.stringify(settings), x.hud_configure),
    setMarket: doc => text(doc, x.hud_market),
    rows: () => { if (!x.hud_rows) return null; x.hud_rows(); return json(); },        // (an older reader file has no such thing)
    hotbarRect: (cw, ch, ox, oy) => { x.hotbar_rect(cw, ch, ox, oy); return json(); },
    slots: (rgba, [rx, ry, rw, rh], [cw, ch, ox, oy], now) => { x.hud_slots(put("slots", rgba), rx, ry, rw, rh, cw, ch, ox, oy, now); return json(); },
    mapPrepare: (rgba, fw, fh, [cw, ch, ox, oy], now) => x.map_prepare(put("full", rgba), fw, fh, cw, ch, ox, oy, now),
    tensor: i => { const width = x.tensor(i); return { width, data: new Float32Array(output().slice().buffer) }; },
    mapFinish: indices => text(JSON.stringify(indices), x.map_finish) === 1,
    mapState: () => { x.map_state(); return json(); },
    monsters: () => { x.monsters(); return json(); },
    prices: names => { text(JSON.stringify(names), x.prices); return json(); },
  };
}
