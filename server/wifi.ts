import { execFile } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import { promisify } from 'node:util';
import type { WifiNetwork, WifiStatus } from '../src/types.ts';

const execFileAsync = promisify(execFile);
const PORT = Number.parseInt(process.env.PORT || '3000', 10);

function getNmcliBin(): string | null {
  for (const candidate of ['/usr/bin/nmcli', '/bin/nmcli']) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return null;
}

async function runNmcli(args: string[], timeoutMs = 8000): Promise<{ ok: boolean; stdout: string; stderr: string }> {
  const bin = getNmcliBin();
  if (!bin || os.platform() !== 'linux') {
    return { ok: false, stdout: '', stderr: 'NetworkManager (nmcli) is not available.' };
  }

  try {
    const { stdout, stderr } = await execFileAsync(bin, args, { timeout: timeoutMs });
    return { ok: true, stdout: stdout || '', stderr: stderr || '' };
  } catch (err) {
    const errorObj = err as { stdout?: string; stderr?: string; message?: string };
    const stderr = (errorObj.stderr || errorObj.message || '').trim();
    const low = stderr.toLowerCase();
    if (low.includes('not authorized') || low.includes('permission') || low.includes('insufficient privileges')) {
      try {
        const { stdout, stderr: sudoErr } = await execFileAsync('sudo', ['-n', bin, ...args], { timeout: timeoutMs });
        return { ok: true, stdout: stdout || '', stderr: sudoErr || '' };
      } catch (err2) {
        const e2 = err2 as { stdout?: string; stderr?: string; message?: string };
        return { ok: false, stdout: e2.stdout || '', stderr: (e2.stderr || e2.message || stderr).trim() };
      }
    }
    return { ok: false, stdout: errorObj.stdout || '', stderr };
  }
}

function splitTerseLine(line: string): string[] {
  const fields: string[] = [];
  let cur = '';
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '\\' && i + 1 < line.length && (line[i + 1] === ':' || line[i + 1] === '\\')) {
      cur += line[i + 1];
      i += 1;
      continue;
    }
    if (ch === ':') {
      fields.push(cur);
      cur = '';
    } else {
      cur += ch;
    }
  }
  fields.push(cur);
  return fields;
}

function sanitizeSsid(raw: string): string {
  return (raw || '').replace(/[\x00-\x1f\x7f]/g, '').trim().slice(0, 64);
}

function getDeviceIpv4(deviceName: string | null): string | null {
  const ifaces = os.networkInterfaces();
  if (deviceName && ifaces[deviceName]) {
    for (const info of ifaces[deviceName] || []) {
      if (info.family === 'IPv4' && !info.internal) {
        return info.address;
      }
    }
  }
  for (const entries of Object.values(ifaces)) {
    for (const info of entries || []) {
      if (info.family === 'IPv4' && !info.internal) {
        return info.address;
      }
    }
  }
  return null;
}

async function getWifiDevice(): Promise<{ device: string | null; connected: boolean; profileName: string | null }> {
  const res = await runNmcli(['-t', '-f', 'DEVICE,TYPE,STATE,CONNECTION', 'device'], 4000);
  if (!res.ok) return { device: null, connected: false, profileName: null };

  let wifiDevice: string | null = null;
  for (const line of res.stdout.split('\n')) {
    const parts = splitTerseLine(line);
    if (parts.length < 4) continue;
    const [dev, devType, state, conn] = parts;
    if (devType === 'wifi') {
      wifiDevice = dev;
      if (state === 'connected' || state.startsWith('connected ')) {
        return { device: dev, connected: true, profileName: conn || null };
      }
    }
  }
  return { device: wifiDevice, connected: false, profileName: null };
}

async function getSavedProfiles(): Promise<Map<string, string>> {
  const map = new Map<string, string>();
  const res = await runNmcli(['-t', '-f', 'NAME,UUID,TYPE', 'connection', 'show'], 4000);
  if (!res.ok) return map;

  for (const line of res.stdout.split('\n')) {
    const parts = splitTerseLine(line);
    if (parts.length < 3) continue;
    const [name, uuid, type] = parts;
    if (type !== '802-11-wireless') continue;
    const detail = await runNmcli(['-g', '802-11-wireless.ssid', 'connection', 'show', 'uuid', uuid], 3000);
    const ssid = detail.ok ? detail.stdout.trim() : '';
    if (ssid) {
      if (!map.has(ssid)) map.set(ssid, name);
    } else if (name && !map.has(name)) {
      map.set(name, name);
    }
  }
  return map;
}

export async function getWifiStatus(): Promise<WifiStatus> {
  const hostname = os.hostname() || 'storybox';
  const { device, connected, profileName } = await getWifiDevice();
  if (!device) {
    return {
      available: false,
      connected: false,
      ssid: null,
      ip: null,
      hostname,
      signal: 0,
      parentUrl: `http://${hostname}.local:${PORT}/parent`,
    };
  }

  let activeSsid: string | null = null;
  let activeSignal = 0;
  if (connected) {
    const listRes = await runNmcli(['-t', '-f', 'ACTIVE,SSID,SIGNAL', 'dev', 'wifi'], 4000);
    if (listRes.ok) {
      for (const line of listRes.stdout.split('\n')) {
        const parts = splitTerseLine(line);
        if (parts.length >= 3 && parts[0] === 'yes') {
          activeSsid = parts[1] || profileName;
          activeSignal = Math.max(0, Math.min(100, Number.parseInt(parts[2] || '0', 10) || 0));
          break;
        }
      }
    }
    if (!activeSsid) activeSsid = profileName;
  }

  const ip = connected ? getDeviceIpv4(device) : null;
  const hostDisplay = ip || `${hostname}.local`;

  return {
    available: true,
    connected: Boolean(connected && activeSsid),
    ssid: connected ? activeSsid : null,
    ip,
    hostname,
    signal: activeSignal,
    parentUrl: `http://${hostDisplay}:${PORT}/parent`,
  };
}

export async function scanWifiNetworks(rescan = true): Promise<{
  available: boolean;
  networks: WifiNetwork[];
  error: string | null;
}> {
  const { device } = await getWifiDevice();
  if (!device) {
    return {
      available: false,
      networks: [],
      error: 'No Wi-Fi adapter detected on this host. On Raspberry Pi, nearby Wi-Fi networks appear here.',
    };
  }

  if (rescan) {
    const scanRes = await runNmcli(['device', 'wifi', 'rescan'], 8000);
    if (scanRes.ok) {
      await new Promise((r) => setTimeout(r, 350));
    }
  }

  const listRes = await runNmcli(['-t', '-f', 'IN-USE,SSID,SIGNAL,SECURITY', 'dev', 'wifi', 'list'], 6000);
  if (!listRes.ok) {
    return {
      available: true,
      networks: [],
      error: listRes.stderr || 'Could not scan Wi-Fi networks.',
    };
  }

  const savedProfiles = await getSavedProfiles();
  const bySsid = new Map<string, WifiNetwork>();

  for (const line of listRes.stdout.split('\n')) {
    const parts = splitTerseLine(line);
    if (parts.length < 4) continue;
    const [inUseRaw, ssidRaw, sigRaw, secRaw] = parts;
    const ssid = sanitizeSsid(ssidRaw);
    if (!ssid) continue;
    const inUse = inUseRaw.trim() === '*';
    const signal = Math.max(0, Math.min(100, Number.parseInt(sigRaw || '0', 10) || 0));
    const secClean = secRaw.trim() === '--' ? '' : secRaw.trim();

    const existing = bySsid.get(ssid);
    if (!existing) {
      bySsid.set(ssid, {
        ssid,
        signal,
        security: secClean,
        inUse,
        saved: savedProfiles.has(ssid),
      });
    } else {
      if (inUse) existing.inUse = true;
      if (signal > existing.signal) existing.signal = signal;
      if (!existing.security && secClean) existing.security = secClean;
    }
  }

  const networks = Array.from(bySsid.values()).sort((a, b) => {
    if (a.inUse !== b.inUse) return a.inUse ? -1 : 1;
    if (a.saved !== b.saved) return a.saved ? -1 : 1;
    if (a.signal !== b.signal) return b.signal - a.signal;
    return a.ssid.localeCompare(b.ssid);
  });

  return { available: true, networks, error: null };
}

function friendlyConnectError(raw: string, password: string): string {
  let msg = (raw || '').trim();
  if (password) msg = msg.split(password).join('***');
  const low = msg.toLowerCase();
  if (low.includes('secrets were required') || low.includes('wrong password') || low.includes('psk')) {
    return 'Incorrect Wi-Fi password or password required.';
  }
  if (low.includes('no network with ssid') || low.includes('not found')) {
    return 'Wi-Fi network out of range. Refresh and try again.';
  }
  if (low.includes('not authorized') || low.includes('permission')) {
    return 'Wi-Fi permission denied.';
  }
  return msg || 'Could not connect to Wi-Fi.';
}

export async function connectWifi(
  ssid: string,
  password = '',
): Promise<{ ok: boolean; message: string; status: WifiStatus }> {
  const cleanSsid = sanitizeSsid(ssid);
  if (!cleanSsid || cleanSsid.startsWith('-')) {
    return { ok: false, message: 'Please choose a valid Wi-Fi network.', status: await getWifiStatus() };
  }

  const cleanPw = (password || '').replace(/\x00/g, '');
  const savedProfiles = await getSavedProfiles();

  if (!cleanPw && savedProfiles.has(cleanSsid)) {
    const profileName = savedProfiles.get(cleanSsid)!;
    const upRes = await runNmcli(['--wait', '20', 'connection', 'up', 'id', profileName], 25000);
    if (upRes.ok) {
      return { ok: true, message: `Connected to ${cleanSsid}`, status: await getWifiStatus() };
    }
    const low = upRes.stderr.toLowerCase();
    if (low.includes('secrets were required') || low.includes('password') || low.includes('psk')) {
      return { ok: false, message: 'PASSWORD_REQUIRED', status: await getWifiStatus() };
    }
    return { ok: false, message: friendlyConnectError(upRes.stderr, ''), status: await getWifiStatus() };
  }

  const cmd = ['--wait', '20', 'device', 'wifi', 'connect', cleanSsid];
  if (cleanPw) cmd.push('password', cleanPw);

  let connRes = await runNmcli(cmd, 25000);
  if (!connRes.ok && cleanPw && savedProfiles.has(cleanSsid)) {
    await runNmcli(['connection', 'delete', 'id', savedProfiles.get(cleanSsid)!], 8000);
    connRes = await runNmcli(cmd, 25000);
  }

  if (connRes.ok) {
    return { ok: true, message: `Connected to ${cleanSsid}`, status: await getWifiStatus() };
  }

  return { ok: false, message: friendlyConnectError(connRes.stderr, cleanPw), status: await getWifiStatus() };
}
