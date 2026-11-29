import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { parseFile } from 'music-metadata';
import type { Bookmark, Collection, CollectionKind, PlayerSettings, Track } from '../src/types.ts';

const AUDIO_EXTENSIONS = new Set(['.mp3', '.m4a', '.m4b', '.ogg', '.opus', '.wav', '.flac']);
const COVER_FILENAMES = ['cover.jpg', 'cover.jpeg', 'cover.png', 'cover.webp', 'folder.jpg', 'folder.png'];

export const MEDIA_DIR = path.resolve(process.env.STORYBOX_MEDIA_DIR || path.join(process.cwd(), 'media'));
export const DATA_DIR = path.resolve(process.env.STORYBOX_DATA_DIR || path.join(process.cwd(), 'data'));
export const COVERS_DIR = path.join(DATA_DIR, 'covers');
const STATE_FILE = path.join(DATA_DIR, 'state.json');

interface CollectionMetaOverride {
  title?: string;
  author?: string;
  kind?: CollectionKind;
  coverUrl?: string;
  isStarter?: boolean;
}

interface PersistedState {
  seeded: boolean;
  collections: Collection[];
  overrides: Record<string, CollectionMetaOverride>;
  bookmarks: Record<string, Bookmark>;
  settings: PlayerSettings;
}

const DEFAULT_SETTINGS: PlayerSettings = {
  maxVolumePercent: 65,
  currentVolumePercent: 50,
  audioOutput: 'auto',
  nightMode: true,
  kioskOrientation: 'auto',
  lastPlayedCollectionId: null,
};

let state: PersistedState = {
  seeded: false,
  collections: [],
  overrides: {},
  bookmarks: {},
  settings: { ...DEFAULT_SETTINGS },
};

export function sanitizeSlug(input: string): string {
  const cleaned = input
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return cleaned || `item-${Date.now()}`;
}

export function safeResolveUnder(rootDir: string, ...segments: string[]): string {
  const resolvedRoot = path.resolve(rootDir);
  const resolvedTarget = path.resolve(resolvedRoot, ...segments);
  if (resolvedTarget !== resolvedRoot && !resolvedTarget.startsWith(resolvedRoot + path.sep)) {
    throw new Error('Invalid path traversal attempt');
  }
  return resolvedTarget;
}

function getMimeType(filename: string): string {
  const ext = path.extname(filename).toLowerCase();
  switch (ext) {
    case '.mp3':
      return 'audio/mpeg';
    case '.m4a':
    case '.m4b':
      return 'audio/mp4';
    case '.ogg':
    case '.opus':
      return 'audio/ogg';
    case '.wav':
      return 'audio/wav';
    case '.flac':
      return 'audio/flac';
    default:
      return 'application/octet-stream';
  }
}

function titleCaseFromFilename(filename: string): string {
  const stem = path.basename(filename, path.extname(filename));
  return stem
    .replace(/^\d+[\s._-]*/, '')
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim() || stem;
}

function createGentleMusicBoxWav(notesHz: number[], durationSec = 28): Buffer {
  const sampleRate = 22050;
  const totalSamples = Math.floor(sampleRate * durationSec);
  const dataSize = totalSamples * 2;
  const buffer = Buffer.alloc(44 + dataSize);

  // RIFF WAVE header
  buffer.write('RIFF', 0);
  buffer.writeUInt32LE(36 + dataSize, 4);
  buffer.write('WAVE', 8);
  buffer.write('fmt ', 12);
  buffer.writeUInt32LE(16, 16); // PCM chunk size
  buffer.writeUInt16LE(1, 20); // PCM format
  buffer.writeUInt16LE(1, 22); // Mono
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(sampleRate * 2, 28);
  buffer.writeUInt16LE(2, 32);
  buffer.writeUInt16LE(16, 34);
  buffer.write('data', 36);
  buffer.writeUInt32LE(dataSize, 40);

  const notePeriodSec = 1.6;
  for (let i = 0; i < totalSamples; i++) {
    const t = i / sampleRate;
    const noteIndex = Math.floor(t / notePeriodSec) % notesHz.length;
    const localT = t % notePeriodSec;
    const freq = notesHz[noteIndex];
    const warmBass = freq * 0.5;

    // Gentle pluck envelope + smooth fade-in/out at track boundaries
    const noteEnv = Math.min(1, localT / 0.03) * Math.exp(-localT * 2.1);
    const trackEnv = Math.min(1, t / 0.4) * Math.min(1, (durationSec - t) / 0.6);

    const tone =
      0.65 * Math.sin(2 * Math.PI * freq * t) +
      0.22 * Math.sin(2 * Math.PI * warmBass * t) +
      0.1 * Math.sin(2 * Math.PI * (freq * 2) * t);

    const sample = Math.max(-1, Math.min(1, tone * noteEnv * trackEnv * 0.35));
    buffer.writeInt16LE(Math.round(sample * 32767), 44 + i * 2);
  }

  return buffer;
}

async function seedStarterLibraryIfNeeded(): Promise<void> {
  if (state.seeded) return;

  const existingEntries = await fs.readdir(MEDIA_DIR).catch(() => []);
  if (existingEntries.length > 0) {
    state.seeded = true;
    return;
  }

  const starters: Array<{
    folder: string;
    title: string;
    author: string;
    kind: CollectionKind;
    coverUrl: string;
    tracks: Array<{ file: string; notes: number[]; duration: number }>;
  }> = [
    {
      folder: 'starlight-fox-tales',
      title: 'The Starlight Fox Tales',
      author: 'Clara Hawthorne',
      kind: 'audiobook',
      coverUrl: '/src/assets/images/cover_starlight_fox_1795955058223.jpg',
      tracks: [
        { file: '01 Chapter 1 - Lantern in the Pines.wav', notes: [261.63, 293.66, 329.63, 392.0, 440.0, 392.0], duration: 32 },
        { file: '02 Chapter 2 - The Midnight Brook.wav', notes: [293.66, 329.63, 392.0, 440.0, 523.25, 440.0], duration: 36 },
        { file: '03 Chapter 3 - Sleepy Hollow Den.wav', notes: [392.0, 329.63, 293.66, 261.63, 293.66, 261.63], duration: 30 },
      ],
    },
    {
      folder: 'cloud-express-adventures',
      title: 'Cloud Express Adventures',
      author: 'Arthur Finch',
      kind: 'audiobook',
      coverUrl: '/src/assets/images/cover_cloud_express_1795955057183.jpg',
      tracks: [
        { file: '01 All Aboard at Sunset.wav', notes: [329.63, 392.0, 440.0, 523.25, 440.0, 392.0], duration: 30 },
        { file: '02 Over the Golden Hills.wav', notes: [261.63, 329.63, 392.0, 523.25, 392.0, 329.63], duration: 34 },
      ],
    },
    {
      folder: 'coral-garden-stories',
      title: 'Tilly Turtle & the Coral Reef',
      author: 'Marina Brooks',
      kind: 'audiobook',
      coverUrl: '/src/assets/images/cover_ocean_turtle_1795955057959.jpg',
      tracks: [
        { file: '01 Sunbeams in the Lagoon.wav', notes: [293.66, 349.23, 440.0, 523.25, 440.0, 349.23], duration: 28 },
        { file: '02 The Glowing Jellyfish Parade.wav', notes: [349.23, 392.0, 440.0, 587.33, 523.25, 440.0], duration: 32 },
      ],
    },
    {
      folder: 'wooden-music-box-lullabies',
      title: 'Wooden Music Box Lullabies',
      author: 'Nursery Chimes',
      kind: 'music',
      coverUrl: '/src/assets/images/cover_music_box_1795955058622.jpg',
      tracks: [
        { file: '01 Twinkle Lantern Waltz.wav', notes: [392.0, 440.0, 523.25, 587.33, 523.25, 440.0], duration: 28 },
        { file: '02 Rain on the Oak Roof.wav', notes: [261.63, 329.63, 392.0, 440.0, 392.0, 329.63], duration: 28 },
        { file: '03 Goodnight Chimes.wav', notes: [329.63, 293.66, 261.63, 220.0, 261.63, 196.0], duration: 30 },
      ],
    },
  ];

  for (const item of starters) {
    const dir = safeResolveUnder(MEDIA_DIR, item.folder);
    await fs.mkdir(dir, { recursive: true });
    for (const track of item.tracks) {
      const targetFile = safeResolveUnder(dir, track.file);
      const wav = createGentleMusicBoxWav(track.notes, track.duration);
      await fs.writeFile(targetFile, wav);
    }
    state.overrides[item.folder] = {
      title: item.title,
      author: item.author,
      kind: item.kind,
      coverUrl: item.coverUrl,
      isStarter: true,
    };
  }

  state.seeded = true;
  state.bookmarks['starlight-fox-tales'] = {
    collectionId: 'starlight-fox-tales',
    trackId: crypto.createHash('sha1').update('starlight-fox-tales/01 Chapter 1 - Lantern in the Pines.wav').digest('hex').slice(0, 12),
    trackIndex: 0,
    positionSec: 12,
    completed: false,
    updatedAt: new Date().toISOString(),
  };
  state.settings.lastPlayedCollectionId = 'starlight-fox-tales';
  await persistState();
}

export async function persistState(): Promise<void> {
  await fs.mkdir(DATA_DIR, { recursive: true });
  const tempPath = `${STATE_FILE}.tmp`;
  await fs.writeFile(tempPath, JSON.stringify(state, null, 2), 'utf8');
  await fs.rename(tempPath, STATE_FILE);
}

export async function initStorage(): Promise<void> {
  await fs.mkdir(MEDIA_DIR, { recursive: true });
  await fs.mkdir(DATA_DIR, { recursive: true });
  await fs.mkdir(COVERS_DIR, { recursive: true });

  try {
    const raw = await fs.readFile(STATE_FILE, 'utf8');
    const parsed = JSON.parse(raw) as Partial<PersistedState>;
    state = {
      seeded: Boolean(parsed.seeded),
      collections: Array.isArray(parsed.collections) ? parsed.collections : [],
      overrides: parsed.overrides || {},
      bookmarks: parsed.bookmarks || {},
      settings: {
        ...DEFAULT_SETTINGS,
        ...(parsed.settings || {}),
      },
    };
  } catch {
    state = {
      seeded: false,
      collections: [],
      overrides: {},
      bookmarks: {},
      settings: { ...DEFAULT_SETTINGS },
    };
  }

  await seedStarterLibraryIfNeeded();
  await scanLibrary();
}

async function extractEmbeddedCover(filePath: string, collectionId: string): Promise<string | null> {
  try {
    const metadata = await parseFile(filePath, { duration: true });
    const picture = metadata.common.picture?.[0];
    if (!picture) return null;

    const ext = picture.format.includes('png') ? '.png' : picture.format.includes('webp') ? '.webp' : '.jpg';
    const coverFilename = `${collectionId}-embedded${ext}`;
    const coverPath = safeResolveUnder(COVERS_DIR, coverFilename);
    await fs.writeFile(coverPath, picture.data);
    return `/api/media/cover/${encodeURIComponent(coverFilename)}`;
  } catch {
    return null;
  }
}

export async function scanLibrary(): Promise<Collection[]> {
  await fs.mkdir(MEDIA_DIR, { recursive: true });
  const entries = await fs.readdir(MEDIA_DIR, { withFileTypes: true });
  const folders = entries.filter((e) => e.isDirectory()).sort((a, b) => a.name.localeCompare(b.name));

  const nextCollections: Collection[] = [];

  for (const folder of folders) {
    const folderName = folder.name;
    const collectionId = folderName;
    const folderPath = safeResolveUnder(MEDIA_DIR, folderName);
    const files = await fs.readdir(folderPath, { withFileTypes: true });

    const audioFiles = files
      .filter((f) => f.isFile() && AUDIO_EXTENSIONS.has(path.extname(f.name).toLowerCase()))
      .map((f) => f.name)
      .sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));

    if (audioFiles.length === 0) continue;

    const override = state.overrides[collectionId] || {};
    let detectedTitle = override.title;
    let detectedAuthor = override.author;
    let coverUrl = override.coverUrl || '';

    // Check for local folder cover image if no override cover
    if (!coverUrl) {
      const localCover = files.find((f) => f.isFile() && COVER_FILENAMES.includes(f.name.toLowerCase()));
      if (localCover) {
        coverUrl = `/api/media/folder-cover/${encodeURIComponent(folderName)}/${encodeURIComponent(localCover.name)}`;
      }
    }

    const tracks: Track[] = [];
    let totalDurationSec = 0;

    for (let index = 0; index < audioFiles.length; index++) {
      const filename = audioFiles[index];
      const fullPath = safeResolveUnder(folderPath, filename);
      const trackId = crypto.createHash('sha1').update(`${folderName}/${filename}`).digest('hex').slice(0, 12);

      let title = titleCaseFromFilename(filename);
      let durationSec = 0;
      let trackNumber = index + 1;

      try {
        const meta = await parseFile(fullPath, { duration: true });
        if (meta.common.title) {
          title = meta.common.title;
        }
        if (typeof meta.common.trackNumber === 'number' && meta.common.trackNumber > 0) {
          trackNumber = meta.common.trackNumber;
        }
        if (typeof meta.format.duration === 'number' && Number.isFinite(meta.format.duration)) {
          durationSec = Math.round(meta.format.duration);
        }
        if (index === 0) {
          if (!detectedTitle && meta.common.album) {
            detectedTitle = meta.common.album;
          }
          if (!detectedAuthor && (meta.common.albumArtist || meta.common.artist)) {
            detectedAuthor = meta.common.albumArtist || meta.common.artist;
          }
        }
      } catch {
        // Fallback to filename metadata
      }

      if (!coverUrl && index === 0) {
        const embedded = await extractEmbeddedCover(fullPath, collectionId);
        if (embedded) {
          coverUrl = embedded;
        }
      }

      totalDurationSec += durationSec;
      tracks.push({
        id: trackId,
        title,
        trackNumber,
        filename,
        durationSec,
        mimeType: getMimeType(filename),
        streamUrl: `/api/media/stream/${encodeURIComponent(collectionId)}/${encodeURIComponent(trackId)}`,
      });
    }

    tracks.sort((a, b) => a.trackNumber - b.trackNumber || a.filename.localeCompare(b.filename, undefined, { numeric: true }));

    const kind: CollectionKind =
      override.kind ||
      (tracks.some((t) => t.durationSec > 480 || /chapter|part|story|book/i.test(t.title)) ? 'audiobook' : 'audiobook');

    nextCollections.push({
      id: collectionId,
      title: detectedTitle || titleCaseFromFilename(folderName),
      author: detectedAuthor || 'StoryBox Library',
      kind,
      coverUrl,
      folderName,
      tracks,
      totalDurationSec,
      isStarter: Boolean(override.isStarter),
    });
  }

  state.collections = nextCollections;
  await persistState();
  return nextCollections;
}

export function getCollections(): Collection[] {
  return state.collections;
}

export function getCollectionById(collectionId: string): Collection | undefined {
  return state.collections.find((c) => c.id === collectionId);
}

export function getBookmarks(): Record<string, Bookmark> {
  return state.bookmarks;
}

export function getSettings(): PlayerSettings {
  return state.settings;
}

export async function saveCollectionOverride(
  collectionId: string,
  patch: Partial<CollectionMetaOverride>,
): Promise<void> {
  state.overrides[collectionId] = {
    ...(state.overrides[collectionId] || {}),
    ...patch,
  };
  await persistState();
}

export async function saveBookmark(bookmark: Bookmark): Promise<Record<string, Bookmark>> {
  state.bookmarks[bookmark.collectionId] = {
    ...bookmark,
    updatedAt: new Date().toISOString(),
  };
  state.settings.lastPlayedCollectionId = bookmark.collectionId;
  await persistState();
  return state.bookmarks;
}

export async function clearBookmark(collectionId: string): Promise<Record<string, Bookmark>> {
  delete state.bookmarks[collectionId];
  if (state.settings.lastPlayedCollectionId === collectionId) {
    state.settings.lastPlayedCollectionId = null;
  }
  await persistState();
  return state.bookmarks;
}

export async function updateSettings(patch: Partial<PlayerSettings>): Promise<PlayerSettings> {
  const nextMax =
    typeof patch.maxVolumePercent === 'number'
      ? Math.max(10, Math.min(100, Math.round(patch.maxVolumePercent)))
      : state.settings.maxVolumePercent;

  const rawVolume =
    typeof patch.currentVolumePercent === 'number'
      ? Math.max(0, Math.min(100, Math.round(patch.currentVolumePercent)))
      : state.settings.currentVolumePercent;

  const clampedVolume = Math.min(rawVolume, nextMax);

  state.settings = {
    ...state.settings,
    ...patch,
    maxVolumePercent: nextMax,
    currentVolumePercent: clampedVolume,
  };
  await persistState();
  return state.settings;
}

export async function deleteCollection(collectionId: string): Promise<void> {
  const collection = getCollectionById(collectionId);
  if (collection) {
    const dir = safeResolveUnder(MEDIA_DIR, collection.folderName);
    await fs.rm(dir, { recursive: true, force: true });
  }
  delete state.overrides[collectionId];
  delete state.bookmarks[collectionId];
  if (state.settings.lastPlayedCollectionId === collectionId) {
    state.settings.lastPlayedCollectionId = null;
  }
  await scanLibrary();
}
