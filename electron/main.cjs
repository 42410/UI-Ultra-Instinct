const { app, BrowserWindow, shell } = require("electron");
const { fork } = require("child_process");
const path = require("path");
const http = require("http");

let serverProcess;
const PORT = 4173;
const serverPath = path.join(__dirname, "..", "server.js");

function waitForServer(tries = 60) {
  return new Promise((resolve, reject) => {
    const check = () => {
      const req = http.get(`http://127.0.0.1:${PORT}/api/status`, res => {
        res.resume();
        if (res.statusCode === 200) resolve();
        else retry();
      });
      req.on("error", retry);
      req.setTimeout(700, () => req.destroy());
    };
    const retry = () => {
      if (--tries <= 0) reject(new Error("Local studio server did not start."));
      else setTimeout(check, 250);
    };
    check();
  });
}

async function createWindow() {
  serverProcess = fork(serverPath, [], {
    env: { ...process.env, ELECTRON_RUN_AS_NODE: "1", PORT: String(PORT), DATA_DIR: path.join(app.getPath("userData"), "data") },
    stdio: "inherit"
  });
  await waitForServer();
  const win = new BrowserWindow({
    width: 1500, height: 940, minWidth: 1000, minHeight: 680,
    backgroundColor: "#090b12",
    title: "UI - Ultra Instinct",
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true }
  });
  win.loadURL(`http://127.0.0.1:${PORT}`);
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
}

app.whenReady().then(createWindow).catch(err => { console.error(err); app.quit(); });
app.on("before-quit", () => { if (serverProcess) serverProcess.kill(); });
app.on("window-all-closed", () => { if (process.platform !== "darwin") app.quit(); });
app.on("activate", () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });