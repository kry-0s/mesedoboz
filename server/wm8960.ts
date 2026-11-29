import { execFile } from 'node:child_process';
import os from 'node:os';
import { promisify } from 'node:util';
import type { AudioOutputMode, HardwareStatus } from '../src/types.ts';

const execFileAsync = promisify(execFile);

class Wm8960Controller {
  private status: HardwareStatus = {
    platform: os.platform(),
    wm8960Detected: false,
    cardIndex: null,
    cardName: null,
    mode: 'software-fallback',
    lastSyncError: null,
  };

  async detect(): Promise<HardwareStatus> {
    if (os.platform() !== 'linux') {
      this.status = {
        platform: os.platform(),
        wm8960Detected: false,
        cardIndex: null,
        cardName: null,
        mode: 'software-fallback',
        lastSyncError: null,
      };
      return this.status;
    }

    try {
      const { stdout } = await execFileAsync('aplay', ['-l'], { timeout: 2000 });
      const lines = stdout.split('\n');
      for (const line of lines) {
        const match = line.match(/^card\s+(\d+):\s+([^\s\[]+)\s+\[([^\]]+)\]/i);
        if (match && /wm8960/i.test(line)) {
          const cardIndex = Number.parseInt(match[1], 10);
          this.status = {
            platform: 'linux',
            wm8960Detected: true,
            cardIndex,
            cardName: match[3] || match[2],
            mode: 'alsa',
            lastSyncError: null,
          };
          return this.status;
        }
      }
    } catch {
      // aplay not installed or no ALSA hardware in container/preview
    }

    this.status = {
      platform: os.platform(),
      wm8960Detected: false,
      cardIndex: null,
      cardName: null,
      mode: 'software-fallback',
      lastSyncError: null,
    };
    return this.status;
  }

  getStatus(): HardwareStatus {
    return this.status;
  }

  async syncVolumeAndRouting(
    requestedPercent: number,
    maxVolumePercent: number,
    outputMode: AudioOutputMode,
  ): Promise<HardwareStatus> {
    const safeVolume = Math.max(0, Math.min(requestedPercent, maxVolumePercent, 100));

    if (!this.status.wm8960Detected || this.status.cardIndex === null) {
      await this.detect();
    }

    if (!this.status.wm8960Detected || this.status.cardIndex === null) {
      return this.status;
    }

    const card = String(this.status.cardIndex);
    try {
      // Enforce parent headphone/speaker ceiling directly on the WM8960 ALSA mixer
      await execFileAsync('amixer', ['-c', card, 'sset', 'Playback', '100%'], { timeout: 2000 }).catch(() => undefined);

      if (outputMode === 'headphone') {
        await execFileAsync('amixer', ['-c', card, 'sset', 'Headphone', `${safeVolume}%`, 'unmute'], { timeout: 2000 });
        await execFileAsync('amixer', ['-c', card, 'sset', 'Speaker', '0%', 'mute'], { timeout: 2000 }).catch(() => undefined);
      } else if (outputMode === 'speaker') {
        await execFileAsync('amixer', ['-c', card, 'sset', 'Speaker', `${safeVolume}%`, 'unmute'], { timeout: 2000 });
        await execFileAsync('amixer', ['-c', card, 'sset', 'Headphone', '0%', 'mute'], { timeout: 2000 }).catch(() => undefined);
      } else {
        await execFileAsync('amixer', ['-c', card, 'sset', 'Headphone', `${safeVolume}%`, 'unmute'], { timeout: 2000 });
        await execFileAsync('amixer', ['-c', card, 'sset', 'Speaker', `${safeVolume}%`, 'unmute'], { timeout: 2000 }).catch(() => undefined);
      }

      this.status.lastSyncError = null;
    } catch (err) {
      this.status.lastSyncError = err instanceof Error ? err.message : 'Failed to update WM8960 ALSA mixer';
    }

    return this.status;
  }
}

export const wm8960 = new Wm8960Controller();
