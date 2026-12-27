// The second reader worker: quickslot potions, the map name, what drops there, and prices. It gets a copy of a captured frame a couple of times a second from
// worker.js, so however long it takes, the pickup reader never waits for it. Its code is downloaded with the signed-in session, like the first one's.
import { loadReader } from "./reader.js";

let reader, ort, model, session = null, ready = null, settings = null, lastMap = -1e9, mapSent = "", marketTimer = null, rowsSent = 0;
const waiting = new Set();          // item names the page wants prices for
const send = o => postMessage(o);

async function api(path) {
  const r = await fetch(session.api + path, { headers: { Authorization: "Bearer " + session.token }, cache: "no-store" });
  if (!r.ok) throw new Error(path + ": server answered " + r.status);
  return r;
}
const file = async name => new Uint8Array(await (await api("/v1/web/files/" + name)).arrayBuffer());

async function load() {
  ort = await import("https://cdn.jsdelivr.net/npm/onnxruntime-web@1.22.0/dist/ort.wasm.min.mjs");
  ort.env.wasm.wasmPaths = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.22.0/dist/";
  ort.env.wasm.numThreads = 1;
  const [wasm, data, onnx] = await Promise.all([file("reader.wasm"), file("hud.json"), file("ocr_rec.onnx")]);
  const loaded = await loadReader(wasm);
  loaded.initHud(data);
  reader = loaded;
  if (settings) reader.configure(settings);
  model = await ort.InferenceSession.create(onnx);
  await market();
  marketTimer = setInterval(market, 3600 * 1000);
}

// the server's live market list; the list inside the download is used until (or unless) it arrives
async function market() {
  try { reader.setMarket(await (await api("/v1/web/prices")).text()); mapSent = ""; }
  catch (e) { console.warn("no market prices", e.message); }
}

// the model takes one picture at a time, and both the map name and unread pickup lines want it
let queue = Promise.resolve();
function read(t) {
  const next = queue.then(async () => {
    const input = new ort.Tensor("float32", t.data, [1, 3, 48, t.width]);
    const result = (await model.run({ [model.inputNames[0]]: input }))[model.outputNames[0]];
    const [, steps, classes] = result.dims, d = result.data, best = new Array(steps);
    for (let s = 0; s < steps; s++) {
      let top = 0;
      for (let c = 1; c < classes; c++) if (d[s * classes + c] > d[s * classes + top]) top = c;
      best[s] = top;
    }
    return best;
  });
  queue = next.catch(() => {});
  return next;
}

async function recognise(count) {
  const out = [];
  for (let i = 0; i < count; i++) out.push(await read(reader.tensor(i)));
  return out;
}

async function look(frame, geo, now) {
  const [cw, ch, ox, oy] = geo;
  const fw = frame.visibleRect.width, fh = frame.visibleRect.height;
  const rect = reader.hotbarRect(cw, ch, ox, oy), [x, y, w, h] = rect;
  const part = new Uint8Array(w * h * 4);
  await frame.copyTo(part, { rect: { x, y, width: w, height: h }, format: "RGBA" });
  let full = null;
  if (now - lastMap > 1) {
    lastMap = now;
    full = new Uint8Array(fw * fh * 4);
    await frame.copyTo(full, { format: "RGBA" });
  }
  frame.close();                       // the capture only lends out a few frames: give it back before the slow part
  const slots = reader.slots(part, rect, geo, now);
  if (full) {
    const n = reader.mapPrepare(full, fw, fh, geo, now);
    if (n) reader.mapFinish(await recognise(n));
  }
  const map = reader.mapState();
  const msg = { slots, map };
  const found = reader.rows();                 // only said when the reader takes up a row count
  if (found && found.n !== rowsSent) { rowsSent = found.n; msg.rows = found.rows; }
  if (map.name && map.name !== mapSent) { mapSent = map.name; msg.monsters = reader.monsters(); }
  send({ hud: msg });
}

function prices() {
  if (!reader || !waiting.size) return;
  const names = [...waiting];
  waiting.clear();
  send({ prices: reader.prices(names) });
}

onmessage = async e => {
  const d = e.data;
  if (d.session) {
    session = d.session;
    ready = load().then(() => { send({ hudReady: true }); prices(); })
      .catch(err => { console.error(err); send({ hudError: "Potions and map name are unavailable: " + (err && err.message || err) }); });
  }
  if (d.token && session) session.token = d.token;
  if (d.settings) { settings = d.settings; if (reader) { reader.configure(settings); mapSent = ""; } }
  if (d.names) { d.names.forEach(n => waiting.add(n)); prices(); }
  if (d.ocr) {
    try {
      await ready;
      const out = [];
      for (const t of d.ocr.tensors) out.push(await read(t));
      send({ ocrResult: { id: d.ocr.id, read: out } });
    } catch (err) { console.error(err); }
  }
  if (d.frame) {
    try { await ready; if (reader && model) await look(d.frame, d.geo, d.now); }
    catch (err) { console.error(err); }
    finally { try { d.frame.close(); } catch (e2) {} send({ hudIdle: true }); }
  }
};
