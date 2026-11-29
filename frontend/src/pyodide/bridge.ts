/**
 * Browser-side Pyodide runtime bridge for the GitHub Pages PWA demo.
 * Runs Treewalk's real Python/SQLite backend in WebAssembly and persists
 * the SQLite database bytes in IndexedDB.
 */

const PYODIDE_CDN = 'https://cdn.jsdelivr.net/pyodide/v0.27.5/full/';
const IDB_NAME = 'treewalk_pyodide_demo';
const IDB_STORE = 'state';
const IDB_KEY = 'treewalk_db_bytes';

declare global {
  interface Window {
    loadPyodide?: (opts: { indexURL: string }) => Promise<PyodideInstance>;
  }
}

interface PyodideInstance {
  loadPackage: (pkgs: string | string[]) => Promise<void>;
  runPythonAsync: (code: string) => Promise<unknown>;
  globals: {
    get: (name: string) => unknown;
    set: (name: string, val: unknown) => void;
  };
  FS: {
    mkdirTree: (path: string) => void;
    writeFile: (path: string, data: Uint8Array | string) => void;
  };
}

let pyodidePromise: Promise<PyodideInstance> | null = null;
let demoGedCache = '';
let rpcQueue: Promise<unknown> = Promise.resolve();

function enqueueRpc<T>(task: () => Promise<T>): Promise<T> {
  const next = rpcQueue.then(task, task);
  rpcQueue = next.then(
    () => undefined,
    () => undefined,
  );
  return next;
}

function openIdb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(IDB_NAME, 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(IDB_STORE)) {
        req.result.createObjectStore(IDB_STORE);
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function loadSavedDb(): Promise<Uint8Array | null> {
  try {
    const db = await openIdb();
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(IDB_STORE, 'readonly');
      const req = tx.objectStore(IDB_STORE).get(IDB_KEY);
      req.onsuccess = () => resolve((req.result as Uint8Array) || null);
      req.onerror = () => reject(req.error);
    });
  } catch {
    return null;
  }
}

async function saveDbBytes(bytes: Uint8Array): Promise<void> {
  try {
    const db = await openIdb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(IDB_STORE, 'readwrite');
      tx.objectStore(IDB_STORE).put(bytes, IDB_KEY);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  } catch {
    // ignore storage quota errors gracefully
  }
}

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    if (window.loadPyodide) {
      resolve();
      return;
    }
    const s = document.createElement('script');
    s.src = src;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error('Failed to load Pyodide runtime from CDN'));
    document.head.appendChild(s);
  });
}

async function getPyodide(): Promise<PyodideInstance> {
  if (pyodidePromise) return pyodidePromise;

  pyodidePromise = (async () => {
    const base = import.meta.env.BASE_URL || '/';
    await loadScript(`${PYODIDE_CDN}pyodide.js`);
    if (!window.loadPyodide) throw new Error('Pyodide loader unavailable');

    const py = await window.loadPyodide({ indexURL: PYODIDE_CDN });
    await py.loadPackage(['sqlite3']);

    const [zipRes, routerRes, gedRes, savedBytes] = await Promise.all([
      fetch(`${base}pyodide/treewalk-py.zip`, { cache: 'no-cache' }),
      fetch(`${base}pyodide/demo_router.py`, { cache: 'no-cache' }),
      fetch(`${base}pyodide/demo-tree.ged`, { cache: 'no-cache' }),
      loadSavedDb(),
    ]);

    if (!zipRes.ok || !routerRes.ok) {
      throw new Error('Failed to load Treewalk Python bundle for browser demo');
    }

    const zipBytes = new Uint8Array(await zipRes.arrayBuffer());
    const routerCode = await routerRes.text();
    demoGedCache = gedRes.ok ? await gedRes.text() : '';

    py.FS.mkdirTree('/treewalk_py');
    py.FS.writeFile('/treewalk_py/treewalk-py.zip', zipBytes);
    py.FS.writeFile('/treewalk_py/demo_router.py', routerCode);

    await py.runPythonAsync(`
import sys, zipfile
with zipfile.ZipFile('/treewalk_py/treewalk-py.zip', 'r') as zf:
    zf.extractall('/treewalk_py')
if '/treewalk_py' not in sys.path:
    sys.path.insert(0, '/treewalk_py')
import demo_router
`);

    py.globals.set('_tw_saved_db', savedBytes);
    py.globals.set('_tw_demo_ged', demoGedCache);
    await py.runPythonAsync(`
raw = bytes(_tw_saved_db.to_py()) if _tw_saved_db is not None else None
demo_router.init_db(raw, _tw_demo_ged)
`);
    return py;
  })();

  return pyodidePromise;
}

export async function pyodideRpc<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  return enqueueRpc(async () => {
    const py = await getPyodide();
    py.globals.set('_tw_method', method);
    py.globals.set('_tw_params', JSON.stringify(params));
    const rawResult = (await py.runPythonAsync(
      `demo_router.handle_rpc(_tw_method, _tw_params)`,
    )) as string;
    const parsed = JSON.parse(rawResult) as {
      ok: boolean;
      data?: T;
      mutated?: boolean;
      error?: string;
    };
    if (!parsed.ok) {
      throw new Error(parsed.error || 'Pyodide operation failed');
    }
    if (parsed.mutated) {
      const dumped = (await py.runPythonAsync(`demo_router.dump_db_bytes()`)) as {
        toJs: () => Uint8Array;
      };
      await saveDbBytes(dumped.toJs());
    }
    return parsed.data as T;
  });
}

export async function resetPyodideDemo(): Promise<void> {
  return enqueueRpc(async () => {
    const py = await getPyodide();
    py.globals.set('_tw_demo_ged', demoGedCache);
    await py.runPythonAsync(`demo_router.reset_demo(_tw_demo_ged)`);
    const dumped = (await py.runPythonAsync(`demo_router.dump_db_bytes()`)) as {
      toJs: () => Uint8Array;
    };
    await saveDbBytes(dumped.toJs());
  });
}

export async function fileToBase64(file: File): Promise<string> {
  const buf = await file.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = '';
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

export async function triggerPyodideExportDownload(fmt: string): Promise<void> {
  const res = await pyodideRpc<{ filename: string; mime: string; base64: string }>('exportFormat', {
    fmt,
  });
  const bin = atob(res.base64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const blob = new Blob([bytes], { type: res.mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = res.filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 5000);
}
