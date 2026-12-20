'use strict';

const {execFile} = require('node:child_process');
const {createReadStream} = require('node:fs');
const {lstat, readdir, stat} = require('node:fs/promises');
const {createServer} = require('node:http');
const path = require('node:path');
const {pipeline} = require('node:stream/promises');

const host = '127.0.0.1';
let port = Number(process.env.MANTA_PORT || 8765);
let origin = `http://${host}:${port}`;
const dataDir = path.join(__dirname, '..', 'Data');
const viewer = path.join(__dirname, 'manta_viewer.html');
const isCsv = name => /\.csv$/i.test(name);

function send(res, code, body, type = 'text/plain; charset=utf-8') {
  res.writeHead(code, {'Content-Type': type});
  res.end(body);
}

async function listCsvs() {
  const entries = await readdir(dataDir, {recursive: true});
  const names = entries.filter(isCsv).map(name => name.replaceAll(path.sep, '/')).sort();
  const files = [];
  for (const name of names) {
    try {
      const info = await lstat(path.join(dataDir, name));
      if (info.isFile()) files.push({name, size: info.size, lastModified: Math.trunc(info.mtimeMs)});
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
  return files;
}

async function sendFile(res, file, info, type) {
  res.writeHead(200, {'Content-Type': type, 'Content-Length': info.size});
  await pipeline(createReadStream(file), res);
}

const server = createServer(async (req, res) => {
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
  if (req.headers.host !== `${host}:${port}` || req.headers['sec-fetch-site'] === 'cross-site' ||
      (req.headers.origin && req.headers.origin !== origin)) {
    return send(res, 403, 'Forbidden');
  }
  if (req.method !== 'GET') return send(res, 405, 'Method not allowed');

  try {
    const url = new URL(req.url, origin);
    if (url.pathname === '/' || url.pathname === '/manta_viewer.html') {
      return await sendFile(res, viewer, await stat(viewer), 'text/html; charset=utf-8');
    }
    if (url.pathname === '/api/datasets') {
      return send(res, 200, JSON.stringify(await listCsvs()), 'application/json; charset=utf-8');
    }
    if (url.pathname === '/api/csv') {
      const name = url.searchParams.get('name');
      // Serve only listed files, so a name cannot point outside Data.
      if (!(await listCsvs()).some(entry => entry.name === name)) return send(res, 404, 'CSV not found');
      const file = path.join(dataDir, name);
      const info = await lstat(file);
      if (!info.isFile()) return send(res, 404, 'CSV not found');
      return await sendFile(res, file, info, 'text/csv; charset=utf-8');
    }
    return send(res, 404, 'Not found');
  } catch (error) {
    if (res.headersSent) return res.destroy();
    if (error.code === 'ENOENT') return send(res, 404, 'File or Data folder not found');
    console.error(error.message);
    return send(res, 500, 'Could not read the file');
  }
});

function openViewer() {
  execFile('rundll32.exe', ['url.dll,FileProtocolHandler', origin + '/'], {windowsHide:true}, error => {
    if (error) console.log(`Open ${origin}/ in your browser.`);
  });
}

server.on('error', error => {
  if (error.code === 'EADDRINUSE' && !process.env.MANTA_PORT && port === 8765) {
    port = 0;
    server.listen(port, host);
    return;
  }
  console.error(`Could not start MANTA viewer on ${origin}: ${error.message}`);
  process.exitCode = 1;
});
server.once('listening', () => {
  port = server.address().port;
  origin = `http://${host}:${port}`;
  console.log(`MANTA viewer: ${origin}/`);
  if (process.argv.includes('--open') && process.platform === 'win32') openViewer();
});
server.listen(port, host);
