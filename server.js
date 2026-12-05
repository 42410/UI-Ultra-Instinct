require("dotenv").config();
const express = require("express");
const cors = require("cors");
const fs = require("fs");
const path = require("path");
const multer = require("multer");
const { randomUUID } = require("crypto");
const { spawn } = require("child_process");

// Load optional local .env values without requiring an extra package.
const envFile = path.join(__dirname, ".env");
if (fs.existsSync(envFile)) {
  for (const line of fs.readFileSync(envFile, "utf8").split(/\\r?\\n/)) {
    const match = line.match(/^\\s*([A-Za-z_][A-Za-z0-9_]*)\\s*=\\s*(.*)\\s*$/);
    if (match && !Object.prototype.hasOwnProperty.call(process.env, match[1])) {
      process.env[match[1]] = match[2].replace(/^["']|["']$/g, "");
    }
  }
}

const app = express();
const PORT = Number(process.env.PORT || 4173);
const ROOT = process.env.DATA_DIR || path.join(__dirname, "data");
const PROJECTS = path.join(ROOT, "projects");
const ASSETS = path.join(ROOT, "assets");
const EXPORTS = path.join(ROOT, "exports");
for (const dir of [ROOT, PROJECTS, ASSETS, EXPORTS]) fs.mkdirSync(dir, { recursive: true });

app.use(cors());
app.use(express.json({ limit: "20mb" }));
app.use("/assets", express.static(ASSETS));
app.use("/exports", express.static(EXPORTS));
app.use(express.static(path.join(__dirname, "public")));

const upload = multer({ dest: ASSETS, limits: { fileSize: 100 * 1024 * 1024 } });
const projectPath = id => path.join(PROJECTS, `${String(id).replace(/[^a-zA-Z0-9_-]/g, "")}.json`);

app.get("/api/status", (_req, res) => res.json({
  ok: true, app: "UI - Ultra Instinct", version: "1.0.0",
  providerConfigured: Boolean(process.env.REPLICATE_API_TOKEN),
  provider: "Replicate", videoModel: process.env.REPLICATE_MODEL || "minimax/video-01"
}));

app.get("/api/projects", (_req, res) => {
  const items = fs.readdirSync(PROJECTS).filter(x => x.endsWith(".json")).map(file => {
    try { return JSON.parse(fs.readFileSync(path.join(PROJECTS, file), "utf8")); } catch { return null; }
  }).filter(Boolean).sort((a,b) => (b.updatedAt || "").localeCompare(a.updatedAt || ""));
  res.json(items);
});
app.post("/api/projects", (req, res) => {
  const now = new Date().toISOString();
  const p = { ...req.body, id: req.body.id || randomUUID(), title: req.body.title || "Untitled animation", scenes: req.body.scenes || [], characters: req.body.characters || [], clips: req.body.clips || [], voiceAssets: req.body.voiceAssets || [], notes: req.body.notes || "", updatedAt: now, createdAt: req.body.createdAt || now };
  fs.writeFileSync(projectPath(p.id), JSON.stringify(p, null, 2));
  res.json(p);
});
app.get("/api/projects/:id", (req, res) => {
  const file = projectPath(req.params.id);
  if (!fs.existsSync(file)) return res.status(404).json({ error: "Project not found" });
  res.json(JSON.parse(fs.readFileSync(file, "utf8")));
});
app.delete("/api/projects/:id", (req, res) => {
  const file = projectPath(req.params.id);
  if (fs.existsSync(file)) fs.unlinkSync(file);
  res.json({ ok: true });
});

app.post("/api/upload", upload.single("file"), (req, res) => {
  if (!req.file) return res.status(400).json({ error: "Choose a file first." });
  const ext = path.extname(req.file.originalname).replace(/[^.a-zA-Z0-9]/g, "");
  const name = req.file.filename + ext;
  const dest = path.join(ASSETS, name);
  fs.renameSync(req.file.path, dest);
  res.json({ url: `/assets/${name}`, name: req.file.originalname, type: req.file.mimetype });
});

async function localImageAsDataUri(imageUrl) {
  try {
    const parsed = new URL(imageUrl, `http://127.0.0.1:${PORT}`);
    if (parsed.pathname.startsWith("/assets/")) {
      const file = path.join(ASSETS, path.basename(parsed.pathname));
      if (fs.existsSync(file)) {
        const ext = path.extname(file).toLowerCase();
        const mime = ext === ".png" ? "image/png" : ext === ".webp" ? "image/webp" : ext === ".gif" ? "image/gif" : "image/jpeg";
        return `data:${mime};base64,${fs.readFileSync(file).toString("base64")}`;
      }
    }
  } catch {}
  return imageUrl;
}
app.post("/api/generate", async (req, res) => {
  const token = process.env.REPLICATE_API_TOKEN;
  if (!token) return res.status(400).json({ error: "Add your Replicate API token to the .env file, then restart the studio." });
  const model = process.env.REPLICATE_MODEL || "minimax/video-01";
  try {
    const response = await fetch(`https://api.replicate.com/v1/models/${model}/predictions`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", Prefer: "wait=1" },
      body: JSON.stringify({ input: { prompt: String(req.body.prompt || ""), ...(req.body.image ? { first_frame_image: await localImageAsDataUri(req.body.image) } : {}) } })
    });
    const data = await response.json();
    if (!response.ok) return res.status(response.status).json({ error: data.detail || data.title || "Generation request failed.", details: data });
    res.json({ id: data.id, status: data.status, output: data.output || null, urls: data.urls || null });
  } catch (e) { res.status(500).json({ error: e.message }); }
});
app.get("/api/predictions/:id", async (req, res) => {
  const token = process.env.REPLICATE_API_TOKEN;
  if (!token) return res.status(400).json({ error: "Replicate API token is not configured." });
  try {
    const r = await fetch(`https://api.replicate.com/v1/predictions/${encodeURIComponent(req.params.id)}`, { headers: { Authorization: `Bearer ${token}` } });
    const data = await r.json();
    if (!r.ok) return res.status(r.status).json({ error: data.detail || "Could not check generation." });
    res.json({ id: data.id, status: data.status, output: data.output, error: data.error, logs: data.logs });
  } catch (e) { res.status(500).json({ error: e.message }); }
});

app.post("/api/export", async (req, res) => {
  const clips = (req.body.clips || []).filter(c => c && c.url);
  if (!clips.length) return res.status(400).json({ error: "Add at least one generated video clip to the timeline." });
  const ffmpeg = require("ffmpeg-static");
  if (!ffmpeg) return res.status(500).json({ error: "FFmpeg is not available in this installation." });
  const id = randomUUID();
  const dir = path.join(EXPORTS, id);
  fs.mkdirSync(dir, { recursive: true });
  try {
    const local = [];
    for (let i = 0; i < clips.length; i++) {
      const url = clips[i].url;
      if (!/^https:\/\//i.test(url) && !url.startsWith("/assets/")) continue;
      const source = url.startsWith("/") ? `http://127.0.0.1:${PORT}${url}` : url;
      const response = await fetch(source);
      if (!response.ok) throw new Error("Could not download one of the clips.");
      const file = path.join(dir, `clip-${i}.mp4`);
      fs.writeFileSync(file, Buffer.from(await response.arrayBuffer()));
      local.push(file);
    }
    if (!local.length) throw new Error("No downloadable video clips found.");
    const list = path.join(dir, "list.txt");
    fs.writeFileSync(list, local.map(f => `file '${f.replace(/'/g, "'\\''")}'`).join("\n"));
    const output = path.join(EXPORTS, `${id}.mp4`);
    const child = spawn(ffmpeg, ["-y", "-f", "concat", "-safe", "0", "-i", list, "-c", "copy", output]);
    let error = "";
    child.stderr.on("data", d => error += d.toString());
    child.on("close", code => {
      fs.rmSync(dir, { recursive: true, force: true });
      if (code !== 0) return res.status(500).json({ error: "Video export failed. Clips may use incompatible formats.", details: error.slice(-1000) });
      res.json({ url: `/exports/${id}.mp4`, filename: `UI-Animation-${id.slice(0,8)}.mp4` });
    });
  } catch (e) { fs.rmSync(dir, { recursive: true, force: true }); res.status(500).json({ error: e.message }); }
});

app.listen(PORT, "127.0.0.1", () => console.log(`UI Ultra Instinct running at http://127.0.0.1:${PORT}`));