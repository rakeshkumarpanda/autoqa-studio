const fs = require('node:fs');
const path = require('node:path');

/** Folder and file system helpers: create, clean, list, wait for a download. */
function ensureFolder(folder) {
  fs.mkdirSync(folder, { recursive: true });
  return folder;
}

function cleanFolder(folder) {
  fs.rmSync(folder, { recursive: true, force: true });
  fs.mkdirSync(folder, { recursive: true });
}

function fileExists(file) {
  return fs.existsSync(file) && fs.statSync(file).isFile();
}

function deleteFile(file) {
  fs.rmSync(file, { force: true });
}

function listFiles(folder, extension) {
  if (!fs.existsSync(folder)) return [];
  return fs.readdirSync(folder)
    .filter((name) => !extension || name.toLowerCase().endsWith(extension.toLowerCase()))
    .map((name) => path.join(folder, name));
}

function fileSizeBytes(file) {
  return fs.statSync(file).size;
}

function newestFile(folder) {
  return listFiles(folder).sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs)[0];
}

/** Waits until a file appears and stops growing, for example a browser download. */
async function waitForFile(file, timeoutMs = 30_000) {
  const end = Date.now() + timeoutMs;
  let lastSize = -1;
  while (Date.now() < end) {
    if (fileExists(file)) {
      const size = fileSizeBytes(file);
      if (size > 0 && size === lastSize) return file;
      lastSize = size;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`File ${file} did not appear within ${timeoutMs} ms`);
}

module.exports = { ensureFolder, cleanFolder, fileExists, deleteFile, listFiles, fileSizeBytes, newestFile, waitForFile };
