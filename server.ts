import express from 'express';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import multer from 'multer';
import QRCode from 'qrcode';
import { createServer as createViteServer } from 'vite';
import type { AudioOutputMode, CollectionKind, KioskOrientation } from './src/types.ts';
import {
  COVERS_DIR,
  MEDIA_DIR,
  clearBookmark,
  deleteCollection,
  getBookmarks,
  getCollectionById,
  getCollections,
  getSettings,
  initStorage,
  safeResolveUnder,
  sanitizeSlug,
  saveBookmark,
  saveCollectionOverride,
  scanLibrary,
  updateSettings,
} from './server/storage.ts';
import { connectWifi, getWifiStatus, scanWifiNetworks } from './server/wifi.ts';
import { wm8960 } from './server/wm8960.ts';

const PORT = Number.parseInt(process.env.PORT || '3000', 10);

function getLanUrls(): string[] {
  const interfaces = os.networkInterfaces();
  const urls: string[] = [];
  for (const entries of Object.values(interfaces)) {
    if (!entries) continue;
    for (const info of entries) {
      if (info.family === 'IPv4' && !info.internal) {
        urls.push(`http://${info.address}:${PORT}/parent`);
      }
    }
  }
  if (urls.length === 0) {
    urls.push(`http://localhost:${PORT}/parent`);
  }
  return urls;
}

const upload = multer({
  storage: multer.memoryStorage(),
  limits: {
    fileSize: 512 * 1024 * 1024, // 512 MB per track for long audiobooks
    files: 80,
  },
});

async function startServer() {
  await initStorage();
  const initialHardware = await wm8960.detect();
  const initialSettings = getSettings();
  if (initialHardware.wm8960Detected) {
    await wm8960.syncVolumeAndRouting(
      initialSettings.currentVolumePercent,
      initialSettings.maxVolumePercent,
      initialSettings.audioOutput,
    );
  }

  const app = express();
  app.use(express.json({ limit: '2mb' }));

  // Library snapshot
  app.get('/api/library', (_req, res) => {
    res.json({
      collections: getCollections(),
      bookmarks: getBookmarks(),
      settings: getSettings(),
      hardware: wm8960.getStatus(),
      lanUrls: getLanUrls(),
      mediaDir: MEDIA_DIR,
    });
  });

  // Trigger manual rescan of MEDIA_DIR
  app.post('/api/library/scan', async (_req, res) => {
    try {
      const collections = await scanLibrary();
      res.json({
        collections,
        bookmarks: getBookmarks(),
        settings: getSettings(),
        hardware: wm8960.getStatus(),
      });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Scan failed' });
    }
  });

  // Multipart upload for parent portal
  app.post(
    '/api/upload',
    upload.fields([
      { name: 'audioFiles', maxCount: 80 },
      { name: 'coverFile', maxCount: 1 },
    ]),
    async (req, res) => {
      try {
        const filesMap = req.files as Record<string, Express.Multer.File[]> | undefined;
        const audioFiles = filesMap?.audioFiles || [];
        const coverFile = filesMap?.coverFile?.[0];

        if (audioFiles.length === 0) {
          res.status(400).json({ error: 'Please select at least one audio file (MP3, M4A, M4B, OGG, WAV, or FLAC).' });
          return;
        }

        const existingId = typeof req.body.collectionId === 'string' ? req.body.collectionId.trim() : '';
        const newTitle = typeof req.body.title === 'string' ? req.body.title.trim() : '';
        const author = typeof req.body.author === 'string' ? req.body.author.trim() : '';
        const kind: CollectionKind = req.body.kind === 'music' ? 'music' : 'audiobook';

        let folderName = '';
        if (existingId && getCollectionById(existingId)) {
          folderName = getCollectionById(existingId)!.folderName;
        } else {
          folderName = sanitizeSlug(newTitle || `story-${Date.now()}`);
        }

        const targetDir = safeResolveUnder(MEDIA_DIR, folderName);
        await fsp.mkdir(targetDir, { recursive: true });

        for (const file of audioFiles) {
          const safeFilename = path.basename(file.originalname).replace(/[<>:"/\\|?*\x00-\x1f]/g, '_');
          const targetPath = safeResolveUnder(targetDir, safeFilename);
          await fsp.writeFile(targetPath, file.buffer);
        }

        let uploadedCoverUrl: string | undefined;
        if (coverFile) {
          const ext = path.extname(coverFile.originalname).toLowerCase() || '.jpg';
          const coverFilename = `${folderName}-custom-${Date.now()}${ext}`;
          const coverPath = safeResolveUnder(COVERS_DIR, coverFilename);
          await fsp.writeFile(coverPath, coverFile.buffer);
          uploadedCoverUrl = `/api/media/cover/${encodeURIComponent(coverFilename)}`;
        }

        if (!existingId || newTitle || author || uploadedCoverUrl) {
          await saveCollectionOverride(folderName, {
            ...(newTitle ? { title: newTitle } : {}),
            ...(author ? { author } : {}),
            kind,
            ...(uploadedCoverUrl ? { coverUrl: uploadedCoverUrl } : {}),
            isStarter: false,
          });
        }

        const collections = await scanLibrary();
        res.json({
          ok: true,
          collectionId: folderName,
          collections,
        });
      } catch (err) {
        res.status(500).json({ error: err instanceof Error ? err.message : 'Upload failed' });
      }
    },
  );

  app.post('/api/upload/init', async (req, res) => {
    try {
      const existingId = typeof req.body?.collectionId === 'string' ? req.body.collectionId.trim() : '';
      const newTitle = typeof req.body?.title === 'string' ? req.body.title.trim() : '';
      const author = typeof req.body?.author === 'string' ? req.body.author.trim() : '';
      const kind: CollectionKind = req.body?.kind === 'music' ? 'music' : 'audiobook';

      let folderName = '';
      if (existingId && existingId !== 'new' && getCollectionById(existingId)) {
        folderName = getCollectionById(existingId)!.folderName;
      } else {
        folderName = sanitizeSlug(newTitle || `story-${Date.now()}`);
      }

      const targetDir = safeResolveUnder(MEDIA_DIR, folderName);
      await fsp.mkdir(targetDir, { recursive: true });

      if ((!existingId || existingId === 'new') && (newTitle || author)) {
        await saveCollectionOverride(folderName, {
          ...(newTitle ? { title: newTitle } : {}),
          ...(author ? { author } : {}),
          kind,
          isStarter: false,
        });
      }
      res.json({ ok: true, collectionId: folderName });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Upload init failed' });
    }
  });

  app.post(
    '/api/upload/file',
    express.raw({ type: 'application/octet-stream', limit: '512mb' }),
    async (req, res) => {
      try {
        const collectionId = typeof req.query.collectionId === 'string' ? req.query.collectionId.trim() : '';
        const filenameRaw = typeof req.query.filename === 'string' ? req.query.filename : 'track.mp3';
        if (!collectionId || !Buffer.isBuffer(req.body) || req.body.length === 0) {
          res.status(400).json({ error: 'Invalid raw upload payload' });
          return;
        }
        const safeFilename = path.basename(filenameRaw).replace(/[<>:"/\\|?*\x00-\x1f]/g, '_');
        const targetDir = safeResolveUnder(MEDIA_DIR, collectionId);
        await fsp.mkdir(targetDir, { recursive: true });
        const targetPath = safeResolveUnder(targetDir, safeFilename);
        await fsp.writeFile(targetPath, req.body);
        res.json({ ok: true, filename: safeFilename, bytes: req.body.length });
      } catch (err) {
        res.status(500).json({ error: err instanceof Error ? err.message : 'Raw file write failed' });
      }
    },
  );

  app.post(
    '/api/upload/cover',
    express.raw({ type: 'application/octet-stream', limit: '32mb' }),
    async (req, res) => {
      try {
        const collectionId = typeof req.query.collectionId === 'string' ? req.query.collectionId.trim() : '';
        const filenameRaw = typeof req.query.filename === 'string' ? req.query.filename : 'cover.jpg';
        if (!collectionId || !Buffer.isBuffer(req.body) || req.body.length === 0) {
          res.status(400).json({ error: 'Invalid cover payload' });
          return;
        }
        const ext = path.extname(filenameRaw).toLowerCase() || '.jpg';
        const coverFilename = `${collectionId}-custom-${Date.now()}${ext}`;
        const coverPath = safeResolveUnder(COVERS_DIR, coverFilename);
        await fsp.writeFile(coverPath, req.body);
        res.json({ ok: true, coverUrl: `/api/media/cover/${encodeURIComponent(coverFilename)}` });
      } catch (err) {
        res.status(500).json({ error: err instanceof Error ? err.message : 'Cover upload failed' });
      }
    },
  );

  app.post('/api/upload/complete', async (req, res) => {
    try {
      const collectionId = typeof req.body?.collectionId === 'string' ? req.body.collectionId.trim() : '';
      const newTitle = typeof req.body?.title === 'string' ? req.body.title.trim() : '';
      const author = typeof req.body?.author === 'string' ? req.body.author.trim() : '';
      const kindPatch =
        req.body?.kind === 'music' || req.body?.kind === 'audiobook' ? (req.body.kind as CollectionKind) : undefined;
      const coverUrl = typeof req.body?.coverUrl === 'string' ? req.body.coverUrl : undefined;
      if (!collectionId) {
        res.status(400).json({ error: 'collectionId required' });
        return;
      }
      if (newTitle || author || coverUrl || kindPatch) {
        await saveCollectionOverride(collectionId, {
          ...(newTitle ? { title: newTitle } : {}),
          ...(author ? { author } : {}),
          ...(kindPatch ? { kind: kindPatch } : {}),
          ...(coverUrl ? { coverUrl } : {}),
          isStarter: false,
        });
      }
      const collections = await scanLibrary();
      res.json({ ok: true, collectionId, collections });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Finalize failed' });
    }
  });

  // Update collection metadata or replace cover art
  app.patch('/api/collections/:id', upload.single('coverFile'), async (req, res) => {
    try {
      const collection = getCollectionById(req.params.id);
      if (!collection) {
        res.status(404).json({ error: 'Collection not found' });
        return;
      }

      const patch: { title?: string; author?: string; kind?: CollectionKind; coverUrl?: string } = {};
      if (typeof req.body.title === 'string' && req.body.title.trim()) {
        patch.title = req.body.title.trim();
      }
      if (typeof req.body.author === 'string' && req.body.author.trim()) {
        patch.author = req.body.author.trim();
      }
      if (req.body.kind === 'audiobook' || req.body.kind === 'music') {
        patch.kind = req.body.kind;
      }
      if (req.file) {
        const ext = path.extname(req.file.originalname).toLowerCase() || '.jpg';
        const coverFilename = `${collection.id}-custom-${Date.now()}${ext}`;
        const coverPath = safeResolveUnder(COVERS_DIR, coverFilename);
        await fsp.writeFile(coverPath, req.file.buffer);
        patch.coverUrl = `/api/media/cover/${encodeURIComponent(coverFilename)}`;
      }

      await saveCollectionOverride(collection.id, patch);
      const collections = await scanLibrary();
      res.json({ ok: true, collections });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Update failed' });
    }
  });

  app.delete('/api/collections/:id', async (req, res) => {
    try {
      await deleteCollection(req.params.id);
      res.json({
        ok: true,
        collections: getCollections(),
        bookmarks: getBookmarks(),
        settings: getSettings(),
      });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Delete failed' });
    }
  });

  app.delete('/api/collections/:id/bookmark', async (req, res) => {
    try {
      const bookmarks = await clearBookmark(req.params.id);
      res.json({ ok: true, bookmarks, settings: getSettings() });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Failed to reset bookmark' });
    }
  });

  // Save playback bookmark (supports fetch and navigator.sendBeacon)
  app.post('/api/bookmarks', async (req, res) => {
    try {
      const { collectionId, trackId, trackIndex, positionSec, completed } = req.body || {};
      if (typeof collectionId !== 'string' || typeof trackId !== 'string') {
        res.status(400).json({ error: 'Invalid bookmark payload' });
        return;
      }
      const bookmarks = await saveBookmark({
        collectionId,
        trackId,
        trackIndex: Number.isFinite(trackIndex) ? Math.max(0, Math.floor(trackIndex)) : 0,
        positionSec: Number.isFinite(positionSec) ? Math.max(0, Number(positionSec)) : 0,
        completed: Boolean(completed),
        updatedAt: new Date().toISOString(),
      });
      res.json({ ok: true, bookmarks, settings: getSettings() });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Bookmark save failed' });
    }
  });

  // Parent & player settings + WM8960 ALSA volume sync
  app.patch('/api/settings', async (req, res) => {
    try {
      const body = req.body || {};
      const patch: {
        maxVolumePercent?: number;
        currentVolumePercent?: number;
        audioOutput?: AudioOutputMode;
        nightMode?: boolean;
        kioskOrientation?: KioskOrientation;
      } = {};

      if (typeof body.maxVolumePercent === 'number') patch.maxVolumePercent = body.maxVolumePercent;
      if (typeof body.currentVolumePercent === 'number') patch.currentVolumePercent = body.currentVolumePercent;
      if (body.audioOutput === 'auto' || body.audioOutput === 'headphone' || body.audioOutput === 'speaker') {
        patch.audioOutput = body.audioOutput;
      }
      if (typeof body.nightMode === 'boolean') patch.nightMode = body.nightMode;
      if (body.kioskOrientation === 'auto' || body.kioskOrientation === 'portrait' || body.kioskOrientation === 'landscape') {
        patch.kioskOrientation = body.kioskOrientation;
      }

      const nextSettings = await updateSettings(patch);
      const hardware = await wm8960.syncVolumeAndRouting(
        nextSettings.currentVolumePercent,
        nextSettings.maxVolumePercent,
        nextSettings.audioOutput,
      );

      res.json({ ok: true, settings: nextSettings, hardware });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Settings update failed' });
    }
  });

  // Dedicated lightweight endpoint for real-time volume slider updates
  app.post('/api/hardware/volume', async (req, res) => {
    try {
      const requested = Number(req.body?.volumePercent);
      if (!Number.isFinite(requested)) {
        res.status(400).json({ error: 'volumePercent required' });
        return;
      }
      const nextSettings = await updateSettings({ currentVolumePercent: requested });
      const hardware = await wm8960.syncVolumeAndRouting(
        nextSettings.currentVolumePercent,
        nextSettings.maxVolumePercent,
        nextSettings.audioOutput,
      );
      res.json({ ok: true, settings: nextSettings, hardware });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Volume sync failed' });
    }
  });

  app.post('/api/system/poweroff', (_req, res) => {
    res.json({
      ok: true,
      preview: true,
      message:
        'StoryBox power-off requested. On the Raspberry Pi, wait until the green light stops blinking before unplugging.',
    });
  });

  app.get('/api/wifi/status', async (_req, res) => {
    try {
      const status = await getWifiStatus();
      res.json(status);
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Wi-Fi status failed' });
    }
  });

  app.post('/api/wifi/scan', async (_req, res) => {
    try {
      const result = await scanWifiNetworks(true);
      res.json(result);
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'Wi-Fi scan failed' });
    }
  });

  app.post('/api/wifi/connect', async (req, res) => {
    try {
      const ssid = typeof req.body?.ssid === 'string' ? req.body.ssid : '';
      const password = typeof req.body?.password === 'string' ? req.body.password : '';
      const result = await connectWifi(ssid, password);
      res.json(result);
    } catch (err) {
      res.status(500).json({ ok: false, message: err instanceof Error ? err.message : 'Wi-Fi connect failed' });
    }
  });

  // Generate SVG QR code for the local Wi-Fi Parent Portal URL
  app.get('/api/parent-qr', async (req, res) => {
    try {
      const originFallback = `${req.protocol}://${req.get('host')}/parent`;
      const lanUrls = getLanUrls();
      const targetUrl = lanUrls[0]?.includes('localhost') ? originFallback : lanUrls[0];
      const svg = await QRCode.toString(targetUrl, {
        type: 'svg',
        margin: 1,
        color: { dark: '#1E242B', light: '#FFFFFF' },
      });
      res.json({ url: targetUrl, allUrls: lanUrls, svg });
    } catch (err) {
      res.status(500).json({ error: err instanceof Error ? err.message : 'QR generation failed' });
    }
  });

  // HTTP 206 Byte-Range audio streaming
  app.get('/api/media/stream/:collectionId/:trackId', async (req, res) => {
    try {
      const collection = getCollectionById(req.params.collectionId);
      const track = collection?.tracks.find((t) => t.id === req.params.trackId);
      if (!collection || !track) {
        res.status(404).end();
        return;
      }

      const filePath = safeResolveUnder(MEDIA_DIR, collection.folderName, track.filename);
      const stat = await fsp.stat(filePath);
      const fileSize = stat.size;
      const range = req.headers.range;

      res.setHeader('Accept-Ranges', 'bytes');
      res.setHeader('Content-Type', track.mimeType);
      res.setHeader('Cache-Control', 'no-cache');

      if (range) {
        const match = range.match(/bytes=(\d+)-(\d*)/);
        if (!match) {
          res.status(416).setHeader('Content-Range', `bytes */${fileSize}`).end();
          return;
        }
        const start = Number.parseInt(match[1], 10);
        const end = match[2] ? Math.min(Number.parseInt(match[2], 10), fileSize - 1) : fileSize - 1;
        if (start >= fileSize || start > end) {
          res.status(416).setHeader('Content-Range', `bytes */${fileSize}`).end();
          return;
        }
        res.status(206);
        res.setHeader('Content-Range', `bytes ${start}-${end}/${fileSize}`);
        res.setHeader('Content-Length', end - start + 1);
        fs.createReadStream(filePath, { start, end }).pipe(res);
      } else {
        res.status(200);
        res.setHeader('Content-Length', fileSize);
        fs.createReadStream(filePath).pipe(res);
      }
    } catch {
      res.status(404).end();
    }
  });

  // Serve extracted or uploaded cover images
  app.get('/api/media/cover/:filename', (req, res) => {
    try {
      const target = safeResolveUnder(COVERS_DIR, path.basename(req.params.filename));
      if (!fs.existsSync(target)) {
        res.status(404).end();
        return;
      }
      res.sendFile(target);
    } catch {
      res.status(404).end();
    }
  });

  // Serve cover.jpg / folder.png located directly inside MEDIA_DIR/<folder>
  app.get('/api/media/folder-cover/:folderName/:filename', (req, res) => {
    try {
      const target = safeResolveUnder(
        MEDIA_DIR,
        path.basename(req.params.folderName),
        path.basename(req.params.filename),
      );
      if (!fs.existsSync(target)) {
        res.status(404).end();
        return;
      }
      res.sendFile(target);
    } catch {
      res.status(404).end();
    }
  });

  if (process.env.NODE_ENV !== 'production') {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(process.cwd(), 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`StoryBox server running at http://0.0.0.0:${PORT}`);
    console.log(`Media library folder: ${MEDIA_DIR}`);
  });
}

startServer().catch((err) => {
  console.error('Failed to start StoryBox server:', err);
  process.exit(1);
});
