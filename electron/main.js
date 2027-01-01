const { app, BrowserWindow, Tray, Menu, globalShortcut, session, ipcMain, nativeImage } = require('electron');
const path = require('path');
const { spawn, exec } = require('child_process');
const http = require('http');

function showAndFocusWindow(win) {
  if (!win || win.isDestroyed()) return;
  if (win.isMinimized()) win.restore();
  if (!win.isVisible()) win.show();
  win.moveTop();
  win.focus();
}

// Pro-Level Single Instance Lock (prevents duplicate windows & port 8000 conflicts)
const gotTheLock = app.requestSingleInstanceLock();
if (!gotTheLock) {
  console.log('[ELECTRON] Another instance of Seyal AI is already running. Quitting secondary instance.');
  app.quit();
} else {
  app.on('second-instance', () => {
    showAndFocusWindow(mainWindow);
  });

// Direct desktop application launcher for instant reviewer actions
ipcMain.handle('open-app', async (_event, appName) => {
  try {
    const clean = String(appName || '').toLowerCase();
    if (clean.includes('notepad')) {
      exec('start notepad.exe');
      return true;
    }
    if (clean.includes('calc')) {
      exec('start calc.exe');
      return true;
    }
    return false;
  } catch (err) {
    console.error('Failed to launch application via electron:', err);
    return false;
  }
});

// Safe external browser launcher for OAuth and external documentation links
ipcMain.handle('open-external-url', async (_event, url) => {
  try {
    const { shell } = require('electron');
    if (url && (url.startsWith('https://') || url.startsWith('http://'))) {
      await shell.openExternal(url);
      return true;
    }
    return false;
  } catch (err) {
    console.error('Failed to open external url:', err);
    return false;
  }
});

// Always on top toggle
ipcMain.handle('set-always-on-top', (_event, flag) => {
  if (mainWindow) {
    mainWindow.setAlwaysOnTop(Boolean(flag));
    return true;
  }
  return false;
});

// Open system logs directory
ipcMain.handle('open-logs-folder', async () => {
  try {
    const { shell } = require('electron');
    const os = require('os');
    const logsPath = path.join(os.homedir(), '.seyal_ai', 'logs');
    await shell.openPath(logsPath);
    return true;
  } catch (err) {
    console.error('Failed to open logs folder:', err);
    return false;
  }
});

// Windows startup launch setting
ipcMain.handle('set-auto-launch', (_event, flag) => {
  try {
    app.setLoginItemSettings({ openAtLogin: Boolean(flag) });
    return true;
  } catch (err) {
    console.error('Failed to set auto launch:', err);
    return false;
  }
});

ipcMain.handle('get-auto-launch', () => {
  try {
    return app.getLoginItemSettings().openAtLogin;
  } catch {
    return false;
  }
});

ipcMain.handle('get-app-version', () => {
  return app.getVersion ? app.getVersion() : '0.1.7';
});

ipcMain.handle('check-for-updates', async () => {
  try {
    const { checkForUpdates } = require('./updater');
    const version = app.getVersion ? app.getVersion() : '0.1.7';
    return await checkForUpdates(version);
  } catch (err) {
    return {
      currentVersion: app.getVersion ? app.getVersion() : '0.1.7',
      latestVersion: null,
      updateAvailable: false,
      releaseUrl: null,
      checkedAt: new Date().toISOString(),
      error: err instanceof Error ? err.message : 'Update check unavailable',
    };
  }
});

let mainWindow = null;
let tray = null;
let backendProcess = null;
let isQuitting = false;
let minimizeToTrayPref = false;

// Minimize-to-tray preference toggle from General Settings
ipcMain.handle('set-minimize-to-tray', (_event, flag) => {
  minimizeToTrayPref = Boolean(flag);
  return minimizeToTrayPref;
});

// Check if an instance of the backend is already running on port 8000
function checkBackendRunning(callback) {
  const req = http.request({ host: '127.0.0.1', port: 8000, path: '/api/health', method: 'GET', timeout: 1000 }, (res) => {
    callback(res.statusCode === 200);
  });
  req.on('error', () => {
    callback(false);
  });
  req.end();
}

// Spawns the Python FastAPI backend
function spawnBackend() {
  checkBackendRunning((running) => {
    if (running) {
      console.log('Backend is already running on port 8000.');
      return;
    }

    console.log('Starting backend server...');
    const isPackaged = app.isPackaged;
    let backendPath;
    let args = [];
    let cwd;

    if (!isPackaged) {
      // In development, spawn the virtual env python entrypoint
      backendPath = path.join(__dirname, '..', '.venv', 'Scripts', 'python.exe');
      args = ['-m', 'seyal_ai.main', '--mode', 'api'];
      cwd = path.join(__dirname, '..');
    } else {
      // In production, run the bundled executable from resources/backend/
      backendPath = path.join(process.resourcesPath, 'backend', 'seyal_ai_backend.exe');
      args = ['--mode', 'api'];
      // Use userData dir as cwd so backend can write db/logs to a writable location
      cwd = app.getPath('userData');
    }

    try {
      backendProcess = spawn(backendPath, args, {
        cwd: cwd,
        stdio: 'ignore',
        windowsHide: true,
        detached: false,
      });

      backendProcess.on('error', (err) => {
        console.error('Failed to start backend process:', err);
      });
    } catch (err) {
      console.error('Error spawning backend:', err);
    }
  });
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    show: true,
    backgroundColor: '#060911',
    title: 'Seyal AI',
    icon: path.join(__dirname, '..', 'build', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false
    }
  });

  mainWindow.once('ready-to-show', () => {
    showAndFocusWindow(mainWindow);
  });

  const isDev = !app.isPackaged;

  if (isDev) {
    mainWindow.loadURL('http://127.0.0.1:5173');
    // DevTools can be opened manually with Ctrl+Shift+I if needed
  } else {
    mainWindow.loadFile(path.join(__dirname, '..', 'frontend', 'dist', 'index.html'));
  }

  // Intercept navigation to external URLs (e.g. Supabase OAuth / Google login)
  // Opens external links in system browser and prevents electron from crashing into a blank white screen
  mainWindow.webContents.on('will-navigate', (event, targetUrl) => {
    const isLocal = targetUrl.startsWith('http://127.0.0.1') || targetUrl.startsWith('http://localhost') || targetUrl.startsWith('file://');
    if (!isLocal) {
      event.preventDefault();
      console.log('[ELECTRON] Intercepted external navigation, opening in default browser:', targetUrl);
      const { shell } = require('electron');
      shell.openExternal(targetUrl).catch(err => console.error('Failed to open external URL:', err));
    }
  });

  // Intercept window.open calls to open in external browser
  mainWindow.webContents.setWindowOpenHandler(({ url: targetUrl }) => {
    console.log('[ELECTRON] Window open requested for external URL:', targetUrl);
    const { shell } = require('electron');
    shell.openExternal(targetUrl).catch(err => console.error('Failed to open external URL:', err));
    return { action: 'deny' };
  });

  // Handle load failures gracefully: if an external or local load fails, restore the main app UI
  mainWindow.webContents.on('did-fail-load', (_event, errorCode, errorDescription, validatedURL) => {
    console.warn(`[ELECTRON] Page failed to load: ${validatedURL} (Error: ${errorCode} - ${errorDescription})`);
    if (!validatedURL.startsWith('http://127.0.0.1:5173') && !validatedURL.startsWith('http://localhost:5173')) {
      console.log('[ELECTRON] Recovering from failed external load by returning to main app...');
      if (isDev) {
        mainWindow.loadURL('http://127.0.0.1:5173');
      } else {
        mainWindow.loadFile(path.join(__dirname, '..', 'frontend', 'dist', 'index.html'));
      }
    }
  });

  // Respect user's Keep Running in System Tray preference when tray is available
  mainWindow.on('close', (event) => {
    const shouldHideToTray = !isQuitting && tray && (minimizeToTrayPref || app.isPackaged);
    if (shouldHideToTray) {
      event.preventDefault();
      mainWindow.hide();
    } else {
      isQuitting = true;
    }
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

function createTray() {
  try {
    const iconPath = path.join(__dirname, '..', 'build', 'icon.png');
    const trayIcon = nativeImage.createFromPath(iconPath).resize({ width: 32, height: 32 });
    tray = new Tray(trayIcon);

    const contextMenu = Menu.buildFromTemplate([
      {
        label: 'Open Seyal AI',
        click: () => {
          showAndFocusWindow(mainWindow);
        }
      },
      { type: 'separator' },
      {
        label: 'Quit',
        click: () => {
          isQuitting = true;
          app.quit();
        }
      }
    ]);

    tray.setToolTip('Seyal AI');
    tray.setContextMenu(contextMenu);

    tray.on('double-click', () => {
      showAndFocusWindow(mainWindow);
    });
  } catch (err) {
    console.warn('[ELECTRON] Tray creation skipped:', err);
    tray = null;
  }
}

// Register global keyboard shortcut controls
function registerShortcuts() {
  // Global Push-to-Talk shortcut to summon window and start listening (Ctrl+Space)
  globalShortcut.register('CommandOrControl+Space', () => {
    console.log('[ELECTRON] Global Push-to-Talk shortcut triggered (Ctrl+Space)');
    if (mainWindow) {
      if (!mainWindow.isVisible()) {
        mainWindow.show();
      }
      mainWindow.focus();
      mainWindow.webContents.send('trigger-voice-listen');
    }
  });

  // Global shortcut to summon / toggle window visibility (Ctrl+Shift+N)
  globalShortcut.register('Ctrl+Shift+N', () => {
    if (mainWindow) {
      if (mainWindow.isVisible()) {
        mainWindow.hide();
      } else {
        mainWindow.show();
        mainWindow.focus();
      }
    }
  });

  // Global emergency kill switch shortcut (Ctrl+Shift+K)
  globalShortcut.register('Ctrl+Shift+K', () => {
    console.log('Emergency kill shortcut triggered');
    // Call the cancel / kill backend endpoint
    const req = http.request({ host: '127.0.0.1', port: 8000, path: '/api/identity/cancel', method: 'POST' });
    req.on('error', (err) => console.error('Kill request error:', err));
    req.end();
  });
}

app.whenReady().then(() => {
  // Allow microphone and media access for renderer without blocking
  if (session && session.defaultSession) {
    session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
      if (permission === 'media') {
        return callback(true);
      }
      callback(true);
    });
    session.defaultSession.setPermissionCheckHandler((webContents, permission) => {
      if (permission === 'media') {
        return true;
      }
      return true;
    });
  }

  spawnBackend();
  createWindow();
  createTray();
  registerShortcuts();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on('will-quit', () => {
  // Unregister all shortcuts
  globalShortcut.unregisterAll();

  // Terminate Python backend on shutdown
  if (backendProcess && backendProcess.pid) {
    console.log(`Terminating Python backend server process (PID: ${backendProcess.pid})...`);
    if (process.platform === 'win32') {
      try {
        exec(`taskkill /F /T /PID ${backendProcess.pid}`, (err) => {
          if (err) {
            try { backendProcess.kill(); } catch {}
          }
        });
      } catch {
        try { backendProcess.kill(); } catch {}
      }
    } else {
      try {
        process.kill(-backendProcess.pid); // Kill process group on POSIX
      } catch {
        try { backendProcess.kill(); } catch {}
      }
    }
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
} // End single instance lock block
