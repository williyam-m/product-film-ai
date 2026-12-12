// Acme Tasks: a tiny Electron app used for product-film-ai's desktop-app films and end-to-end tests.
//
//   npm install && npm start
//
// Everything is in memory: each launch is its own throwaway "demo instance".
const { app, BrowserWindow } = require("electron");
const os = require("node:os");
const path = require("node:path");

function createWindow() {
  const win = new BrowserWindow({
    width: Number(process.env.ACME_WIDTH || 1180),
    height: Number(process.env.ACME_HEIGHT || 760),
    title: "Acme Tasks",
    backgroundColor: "#f8fafc",
    show: process.env.ACME_HIDDEN !== "1",
    webPreferences: {
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      // Keep painting when the window is behind others, so a film never stalls.
      backgroundThrottling: false,
    },
  });
  // The signed-in user shown in the sidebar: the machine's user name (product-film-ai swaps it for a persona).
  win.loadFile(path.join(__dirname, "index.html"), { query: { user: os.userInfo().username } });
}

app.whenReady().then(() => {
  if (process.env.ACME_PRINT_PATHS === "1") console.log(`userData=${app.getPath("userData")}`);
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

// Quit when the window closes, on every platform: a film's app should not linger.
app.on("window-all-closed", () => app.quit());
