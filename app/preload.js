'use strict';
// Narrow bridge between the page and the main process (renderer is sandboxed, no Node access).
const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('hairSwap', {
  pathFor: (file) => webUtils.getPathForFile(file),
  registerInput: (p) => ipcRenderer.invoke('register-input', p),
  swap: (a, b) => ipcRenderer.invoke('swap', a, b),
  save: (which) => ipcRenderer.invoke('save', which),
  reveal: (which) => ipcRenderer.invoke('reveal', which),
  engineStatus: () => ipcRenderer.invoke('engine-status'),
  onProgress: (cb) => ipcRenderer.on('progress', (_e, msg) => cb(msg)),
  onEngine: (cb) => ipcRenderer.on('engine', (_e, st) => cb(st)),
});
