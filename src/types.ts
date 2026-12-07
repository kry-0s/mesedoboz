export type CollectionKind = 'audiobook' | 'music';

export type AudioOutputMode = 'auto' | 'headphone' | 'speaker';

export type KioskOrientation = 'auto' | 'portrait' | 'landscape';

export interface Track {
  id: string;
  title: string;
  trackNumber: number;
  filename: string;
  durationSec: number;
  mimeType: string;
  streamUrl: string;
}

export interface Collection {
  id: string;
  title: string;
  author: string;
  kind: CollectionKind;
  coverUrl: string;
  folderName: string;
  tracks: Track[];
  totalDurationSec: number;
  isStarter?: boolean;
}

export interface Bookmark {
  collectionId: string;
  trackId: string;
  trackIndex: number;
  positionSec: number;
  completed: boolean;
  updatedAt: string;
}

export interface PlayerSettings {
  maxVolumePercent: number;
  currentVolumePercent: number;
  audioOutput: AudioOutputMode;
  nightMode: boolean;
  kioskOrientation: KioskOrientation;
  lastPlayedCollectionId: string | null;
}

export interface HardwareStatus {
  platform: string;
  wm8960Detected: boolean;
  cardIndex: number | null;
  cardName: string | null;
  mode: 'alsa' | 'software-fallback';
  lastSyncError: string | null;
}

export interface LibraryPayload {
  collections: Collection[];
  bookmarks: Record<string, Bookmark>;
  settings: PlayerSettings;
  hardware: HardwareStatus;
  lanUrls: string[];
  mediaDir: string;
}

export interface WifiStatus {
  available: boolean;
  connected: boolean;
  ssid: string | null;
  ip: string | null;
  hostname: string;
  signal: number;
  parentUrl: string;
}

export interface WifiNetwork {
  ssid: string;
  signal: number;
  security: string;
  inUse: boolean;
  saved: boolean;
}
