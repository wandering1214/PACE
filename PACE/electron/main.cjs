const { app, BrowserWindow } = require('electron');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');
const http = require('http');

let backendProcess = null;

/** 安装目录：打包后为 PACE.exe 所在目录；开发模式为项目根目录 */
function resolveInstallDir() {
  const isDevArg = process.argv.includes('--dev');
  if (!app.isPackaged || isDevArg) {
    return path.resolve(app.getAppPath(), '..');
  }
  return path.dirname(process.execPath);
}

/** 解析 .env 文件为键值对（不覆盖已有 process.env） */
function parseDotEnvFile(envPath) {
  const out = {};
  if (!fs.existsSync(envPath)) return out;
  try {
    const text = fs.readFileSync(envPath, 'utf8');
    for (const rawLine of text.split(/\r?\n/)) {
      const line = rawLine.trim();
      if (!line || line.startsWith('#') || !line.includes('=')) continue;
      const eq = line.indexOf('=');
      const key = line.slice(0, eq).trim();
      let value = line.slice(eq + 1).trim();
      if (
        (value.startsWith('"') && value.endsWith('"'))
        || (value.startsWith("'") && value.endsWith("'"))
      ) {
        value = value.slice(1, -1);
      }
      if (key && value) out[key] = value;
    }
  } catch (err) {
    console.warn('[env] 读取 .env 失败:', envPath, err.message);
  }
  return out;
}

/** 安装目录 .env → 后端环境变量（TIANDITU_API_KEY 等） */
function resolveBackendEnv(installDir) {
  const envPath = path.join(installDir, '.env');
  const fromFile = parseDotEnvFile(envPath);
  const merged = { ...process.env };

  for (const [key, value] of Object.entries(fromFile)) {
    if (merged[key] === undefined || merged[key] === '') {
      merged[key] = value;
    }
  }

  // 前后端共用一把 Key：兼容旧的 VITE_TIANDITU_API_KEY
  if (!String(merged.TIANDITU_API_KEY || '').trim()) {
    const legacy = String(fromFile.VITE_TIANDITU_API_KEY || merged.VITE_TIANDITU_API_KEY || '').trim();
    if (legacy) {
      merged.TIANDITU_API_KEY = legacy;
      console.log('[env] 已用 VITE_TIANDITU_API_KEY 作为 TIANDITU_API_KEY');
    }
  }

  merged.IATP_INSTALL_DIR = installDir;
  merged.PYTHONUTF8 = '1';

  if (String(merged.TIANDITU_API_KEY || '').trim()) {
    console.log('[env] 已从安装目录 .env 加载 TIANDITU_API_KEY');
  } else if (fs.existsSync(envPath)) {
    console.warn('[env] 安装目录存在 .env 但未配置 TIANDITU_API_KEY');
  } else {
    console.warn(
      '[env] 未找到安装目录 .env:',
      envPath,
      '（请将 .env.example 复制为 .env 并填入天地图 Key）'
    );
  }
  if (String(merged.AMAP_API_KEY || merged.VITE_AMAP_API_KEY || '').trim()) {
    if (!String(merged.AMAP_API_KEY || '').trim()) {
      merged.AMAP_API_KEY = String(merged.VITE_AMAP_API_KEY || '').trim();
    }
    console.log('[env] 已从安装目录 .env 加载 AMAP_API_KEY');
  }

  return merged;
}

function checkBackendHealth() {
  return new Promise((resolve) => {
    const req = http.get('http://127.0.0.1:5000/api/health', (res) => {
      resolve(res.statusCode && res.statusCode >= 200 && res.statusCode < 500);
      res.resume();
    });
    req.on('error', () => resolve(false));
    req.setTimeout(1200, () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitBackendReady(timeoutMs = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const ok = await checkBackendHealth();
    if (ok) return true;
    await new Promise((r) => setTimeout(r, 700));
  }
  return false;
}

function resolveBackendPaths() {
  const isDevArg = process.argv.includes('--dev');
  if (!app.isPackaged || isDevArg) {
    // In dev, app path points to "<project>/electron", so move one level up.
    const root = path.resolve(app.getAppPath(), '..');
    const pythonExe = process.env.BACKEND_PYTHON || path.join(root, 'envs', 'projects', 'python.exe');
    const backendDir = path.join(root, 'projects', 'WebGIS');
    const appPy = path.join(backendDir, 'app.py');
    return { pythonExe, backendDir, appPy };
  }

  const resources = process.resourcesPath;
  const pythonExe = path.join(resources, 'python', 'python.exe');
  const backendDir = path.join(resources, 'backend');
  const appPy = path.join(backendDir, 'app.py');
  return { pythonExe, backendDir, appPy };
}

function startBackend() {
  if (backendProcess) return;
  const { pythonExe, backendDir, appPy } = resolveBackendPaths();
  const installDir = resolveInstallDir();
  const backendEnv = resolveBackendEnv(installDir);

  if (!fs.existsSync(appPy)) {
    console.error('[backend] app.py not found:', appPy);
    return;
  }

  const runtime = fs.existsSync(pythonExe) ? pythonExe : 'python';
  const pyPathParts = [backendDir, backendEnv.PYTHONPATH].filter(Boolean);
  backendProcess = spawn(runtime, [appPy], {
    cwd: backendDir,
    stdio: 'pipe',
    windowsHide: true,
    env: {
      ...backendEnv,
      PYTHONPATH: pyPathParts.join(path.delimiter)
    }
  });

  backendProcess.stdout.on('data', (buf) => {
    console.log(`[backend] ${buf.toString().trim()}`);
  });
  backendProcess.stderr.on('data', (buf) => {
    console.error(`[backend] ${buf.toString().trim()}`);
  });
  backendProcess.on('exit', (code) => {
    console.log(`[backend] exited with code ${code}`);
    backendProcess = null;
  });
}

function stopBackend() {
  if (!backendProcess) return;
  try {
    backendProcess.kill();
  } catch (_) {
    // ignore
  }
  backendProcess = null;
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 1100,
    minHeight: 700,
    title: 'PACE',
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false
    }
  });

  const isDevArg = process.argv.includes('--dev');
  const devUrl = process.env.VITE_DEV_SERVER_URL || 'http://127.0.0.1:5173';
  const distIndexPath = path.join(__dirname, '..', 'dist', 'index.html');

  if (isDevArg) {
    win.loadURL(devUrl);
    win.webContents.openDevTools({ mode: 'detach' });
    return;
  }

  if (fs.existsSync(distIndexPath)) {
    win.loadFile(distIndexPath);
    return;
  }

  console.warn(
    '[electron] dist/index.html 不存在，改为加载开发服务器:',
    devUrl,
    '（请先执行 npm run desktop:build 或 npm run build）'
  );
  win.loadURL(devUrl);
}

app.whenReady().then(async () => {
  startBackend();
  await waitBackendReady(20000);
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('before-quit', () => {
  stopBackend();
});
