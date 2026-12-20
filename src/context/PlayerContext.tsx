import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { Bookmark, Collection, HardwareStatus, PlayerSettings, Track } from '../types.ts';

export type SleepTimerMode = null | { type: 'duration'; endsAtMs: number; totalMinutes: number } | { type: 'end_of_track' };

interface PlayerContextValue {
  loading: boolean;
  error: string | null;
  collections: Collection[];
  bookmarks: Record<string, Bookmark>;
  settings: PlayerSettings;
  hardware: HardwareStatus | null;
  lanUrls: string[];
  mediaDir: string;
  activeCollection: Collection | null;
  activeTrack: Track | null;
  activeTrackIndex: number;
  isPlaying: boolean;
  isBuffering: boolean;
  audioError: string | null;
  currentTime: number;
  duration: number;
  sleepTimer: SleepTimerMode;
  sleepRemainingSec: number | null;
  fadeFactor: number;
  refreshLibrary: (rescanDisk?: boolean) => Promise<void>;
  playCollection: (collection: Collection, startTrackIndex?: number, startSec?: number) => void;
  selectTrack: (trackIndex: number, autoPlay?: boolean) => void;
  togglePlay: () => void;
  seekTo: (seconds: number) => void;
  jumpBy: (deltaSeconds: number) => void;
  nextTrack: () => void;
  prevTrack: () => void;
  setVolume: (percent: number) => void;
  updateSettings: (patch: Partial<PlayerSettings>) => Promise<void>;
  setSleepPreset: (preset: 15 | 30 | 45 | 'end_of_track' | null) => void;
  resetBookmark: (collectionId: string) => Promise<void>;
  deleteCollection: (collectionId: string) => Promise<void>;
}

const DEFAULT_SETTINGS: PlayerSettings = {
  maxVolumePercent: 65,
  currentVolumePercent: 50,
  audioOutput: 'auto',
  nightMode: true,
  kioskOrientation: 'auto',
  lastPlayedCollectionId: null,
};

const PlayerContext = createContext<PlayerContextValue | null>(null);

export function PlayerProvider({ children }: { children: React.ReactNode }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const pendingSeekRef = useRef<number | null>(null);
  const lastBookmarkSaveRef = useRef<number>(0);
  const volumeSyncTimerRef = useRef<number | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [collections, setCollections] = useState<Collection[]>([]);
  const [bookmarks, setBookmarks] = useState<Record<string, Bookmark>>({});
  const [settings, setSettings] = useState<PlayerSettings>(DEFAULT_SETTINGS);
  const [hardware, setHardware] = useState<HardwareStatus | null>(null);
  const [lanUrls, setLanUrls] = useState<string[]>([]);
  const [mediaDir, setMediaDir] = useState<string>('');

  const [activeCollectionId, setActiveCollectionId] = useState<string | null>(null);
  const [activeTrackIndex, setActiveTrackIndex] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isBuffering, setIsBuffering] = useState(false);
  const [audioError, setAudioError] = useState<string | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);

  const [sleepTimer, setSleepTimer] = useState<SleepTimerMode>(null);
  const [sleepRemainingSec, setSleepRemainingSec] = useState<number | null>(null);
  const [fadeFactor, setFadeFactor] = useState<number>(1);

  const activeCollection = useMemo(
    () => collections.find((c) => c.id === activeCollectionId) || null,
    [collections, activeCollectionId],
  );

  const activeTrack = useMemo(
    () => activeCollection?.tracks[activeTrackIndex] || null,
    [activeCollection, activeTrackIndex],
  );

  // Sync Tailwind dark class on <html>
  useEffect(() => {
    document.documentElement.classList.toggle('dark', Boolean(settings.nightMode));
  }, [settings.nightMode]);

  // Create persistent audio element once
  useEffect(() => {
    const audio = new Audio();
    audio.preload = 'metadata';
    audioRef.current = audio;

    return () => {
      audio.pause();
      audio.src = '';
    };
  }, []);

  const refreshLibrary = useCallback(async (rescanDisk = false) => {
    try {
      const res = await fetch(rescanDisk ? '/api/library/scan' : '/api/library', {
        method: rescanDisk ? 'POST' : 'GET',
      });
      if (!res.ok) throw new Error('Could not load library');
      const data = await res.json();
      setCollections(data.collections || []);
      if (data.bookmarks) setBookmarks(data.bookmarks);
      if (data.settings) setSettings(data.settings);
      if (data.hardware) setHardware(data.hardware);
      if (data.lanUrls) setLanUrls(data.lanUrls);
      if (data.mediaDir) setMediaDir(data.mediaDir);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Connection error');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshLibrary(false);
  }, [refreshLibrary]);

  // Flush bookmark to disk
  const flushBookmark = useCallback(
    async (colId: string, trkId: string, trkIndex: number, posSec: number, completed = false) => {
      const safePos = Math.max(0, Math.floor(posSec * 10) / 10);
      setBookmarks((prev) => ({
        ...prev,
        [colId]: {
          collectionId: colId,
          trackId: trkId,
          trackIndex: trkIndex,
          positionSec: safePos,
          completed,
          updatedAt: new Date().toISOString(),
        },
      }));
      setSettings((prev) => ({ ...prev, lastPlayedCollectionId: colId }));

      try {
        await fetch('/api/bookmarks', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            collectionId: colId,
            trackId: trkId,
            trackIndex: trkIndex,
            positionSec: safePos,
            completed,
          }),
        });
      } catch {
        // Silently retry on next periodic tick
      }
    },
    [],
  );

  // Keep effective <audio>.volume clamped by parent maxVolumePercent * sleep fadeFactor
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    const cappedPercent = Math.min(settings.currentVolumePercent, settings.maxVolumePercent);
    const linear = Math.max(0, Math.min(1, (cappedPercent / 100) * fadeFactor));
    audio.volume = linear;
  }, [settings.currentVolumePercent, settings.maxVolumePercent, fadeFactor]);

  // Attach audio element event listeners
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;

    const handleLoadedMetadata = () => {
      setDuration(Number.isFinite(audio.duration) ? audio.duration : activeTrack?.durationSec || 0);
      if (pendingSeekRef.current !== null) {
        const target = Math.min(pendingSeekRef.current, Math.max(0, (audio.duration || 0) - 0.5));
        audio.currentTime = Math.max(0, target);
        setCurrentTime(audio.currentTime);
        pendingSeekRef.current = null;
      }
      setIsBuffering(false);
    };

    const handleTimeUpdate = () => {
      setCurrentTime(audio.currentTime);
      if (activeCollection && activeTrack) {
        const now = Date.now();
        if (now - lastBookmarkSaveRef.current > 4000) {
          lastBookmarkSaveRef.current = now;
          void flushBookmark(activeCollection.id, activeTrack.id, activeTrackIndex, audio.currentTime, false);
        }
      }
    };

    const handlePlay = () => {
      setIsPlaying(true);
      setAudioError(null);
    };

    const handlePause = () => {
      setIsPlaying(false);
      if (!audio.ended && activeCollection && activeTrack && audio.currentTime > 0) {
        void flushBookmark(activeCollection.id, activeTrack.id, activeTrackIndex, audio.currentTime, false);
      }
    };

    const handleWaiting = () => setIsBuffering(true);
    const handleCanPlay = () => setIsBuffering(false);

    const handleError = () => {
      setIsBuffering(false);
      setIsPlaying(false);
      setAudioError('This audio track could not be played.');
    };

    const handleEnded = () => {
      if (!activeCollection || !activeTrack) return;

      // Sleep timer set to "End of Track"
      if (sleepTimer?.type === 'end_of_track') {
        setIsPlaying(false);
        setSleepTimer(null);
        setSleepRemainingSec(null);
        setFadeFactor(1);
        const hasNext = activeTrackIndex + 1 < activeCollection.tracks.length;
        if (hasNext) {
          const nextIdx = activeTrackIndex + 1;
          void flushBookmark(activeCollection.id, activeCollection.tracks[nextIdx].id, nextIdx, 0, false);
        } else {
          void flushBookmark(activeCollection.id, activeTrack.id, activeTrackIndex, 0, true);
        }
        return;
      }

      const nextIndex = activeTrackIndex + 1;
      if (nextIndex < activeCollection.tracks.length) {
        const nextTrackItem = activeCollection.tracks[nextIndex];
        pendingSeekRef.current = 0;
        setActiveTrackIndex(nextIndex);
        setCurrentTime(0);
        setDuration(nextTrackItem.durationSec);
        setAudioError(null);
        setIsBuffering(true);
        audio.src = nextTrackItem.streamUrl;
        void flushBookmark(activeCollection.id, nextTrackItem.id, nextIndex, 0, false);
        void audio.play().catch(() => {
          setIsBuffering(false);
          setIsPlaying(false);
        });
      } else {
        setIsPlaying(false);
        void flushBookmark(activeCollection.id, activeTrack.id, activeTrackIndex, 0, true);
      }
    };

    audio.addEventListener('loadedmetadata', handleLoadedMetadata);
    audio.addEventListener('timeupdate', handleTimeUpdate);
    audio.addEventListener('play', handlePlay);
    audio.addEventListener('pause', handlePause);
    audio.addEventListener('waiting', handleWaiting);
    audio.addEventListener('canplay', handleCanPlay);
    audio.addEventListener('error', handleError);
    audio.addEventListener('ended', handleEnded);

    return () => {
      audio.removeEventListener('loadedmetadata', handleLoadedMetadata);
      audio.removeEventListener('timeupdate', handleTimeUpdate);
      audio.removeEventListener('play', handlePlay);
      audio.removeEventListener('pause', handlePause);
      audio.removeEventListener('waiting', handleWaiting);
      audio.removeEventListener('canplay', handleCanPlay);
      audio.removeEventListener('error', handleError);
      audio.removeEventListener('ended', handleEnded);
    };
  }, [activeCollection, activeTrack, activeTrackIndex, flushBookmark, sleepTimer]);

  // Flush bookmark reliably when page unloads / hides
  useEffect(() => {
    const handleHide = () => {
      const audio = audioRef.current;
      if (!audio || !activeCollection || !activeTrack) return;
      if (audio.currentTime > 0 && navigator.sendBeacon) {
        const payload = new Blob(
          [
            JSON.stringify({
              collectionId: activeCollection.id,
              trackId: activeTrack.id,
              trackIndex: activeTrackIndex,
              positionSec: audio.currentTime,
              completed: false,
            }),
          ],
          { type: 'application/json' },
        );
        navigator.sendBeacon('/api/bookmarks', payload);
      }
    };
    window.addEventListener('pagehide', handleHide);
    return () => window.removeEventListener('pagehide', handleHide);
  }, [activeCollection, activeTrack, activeTrackIndex]);

  // Sleep timer countdown & gentle 30-second fade-out
  useEffect(() => {
    if (!sleepTimer) {
      setSleepRemainingSec(null);
      setFadeFactor(1);
      return;
    }

    if (sleepTimer.type === 'end_of_track') {
      const rem = Math.max(0, Math.ceil((duration || activeTrack?.durationSec || 0) - currentTime));
      setSleepRemainingSec(rem);
      if (isPlaying && rem > 0 && rem <= 15) {
        setFadeFactor(Math.max(0.05, rem / 15));
      } else {
        setFadeFactor(1);
      }
      return;
    }

    const tick = () => {
      const remainingMs = sleepTimer.endsAtMs - Date.now();
      if (remainingMs <= 0) {
        const audio = audioRef.current;
        if (audio) {
          audio.pause();
        }
        setSleepTimer(null);
        setSleepRemainingSec(null);
        setFadeFactor(1);
        return;
      }

      const remSec = Math.ceil(remainingMs / 1000);
      setSleepRemainingSec(remSec);
      if (remainingMs <= 30000) {
        setFadeFactor(Math.max(0.02, remainingMs / 30000));
      } else {
        setFadeFactor(1);
      }
    };

    tick();
    const intervalId = window.setInterval(tick, 400);
    return () => window.clearInterval(intervalId);
  }, [sleepTimer, currentTime, duration, activeTrack, isPlaying]);

  const playCollection = useCallback(
    (collection: Collection, startTrackIndex?: number, startSec?: number) => {
      const audio = audioRef.current;
      if (!audio || collection.tracks.length === 0) return;

      const savedBookmark = bookmarks[collection.id];
      const targetIndex =
        typeof startTrackIndex === 'number'
          ? Math.max(0, Math.min(startTrackIndex, collection.tracks.length - 1))
          : savedBookmark && !savedBookmark.completed
            ? Math.max(0, Math.min(savedBookmark.trackIndex, collection.tracks.length - 1))
            : 0;

      const targetSec =
        typeof startSec === 'number'
          ? Math.max(0, startSec)
          : savedBookmark && !savedBookmark.completed && savedBookmark.trackIndex === targetIndex
            ? savedBookmark.positionSec
            : 0;

      const track = collection.tracks[targetIndex];
      const sameSource = activeCollectionId === collection.id && activeTrackIndex === targetIndex && audio.src.includes(track.streamUrl);

      setActiveCollectionId(collection.id);
      setActiveTrackIndex(targetIndex);
      setAudioError(null);

      if (sameSource) {
        if (typeof startSec === 'number') {
          audio.currentTime = targetSec;
        }
        void audio.play().catch(() => setIsPlaying(false));
        return;
      }

      setIsBuffering(true);
      setCurrentTime(targetSec);
      setDuration(track.durationSec);
      pendingSeekRef.current = targetSec;
      audio.src = track.streamUrl;
      audio.load();
      void flushBookmark(collection.id, track.id, targetIndex, targetSec, false);
      void audio.play().catch(() => {
        setIsBuffering(false);
        setIsPlaying(false);
      });
    },
    [activeCollectionId, activeTrackIndex, bookmarks, flushBookmark],
  );

  const selectTrack = useCallback(
    (trackIndex: number, autoPlay = true) => {
      const audio = audioRef.current;
      if (!audio || !activeCollection) return;
      const safeIndex = Math.max(0, Math.min(trackIndex, activeCollection.tracks.length - 1));
      const track = activeCollection.tracks[safeIndex];
      pendingSeekRef.current = 0;
      setActiveTrackIndex(safeIndex);
      setCurrentTime(0);
      setDuration(track.durationSec);
      setAudioError(null);
      setIsBuffering(true);
      audio.src = track.streamUrl;
      audio.load();
      void flushBookmark(activeCollection.id, track.id, safeIndex, 0, false);
      if (autoPlay) {
        void audio.play().catch(() => {
          setIsBuffering(false);
          setIsPlaying(false);
        });
      } else {
        setIsBuffering(false);
      }
    },
    [activeCollection, flushBookmark],
  );

  const togglePlay = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    if (!activeCollection && collections.length > 0) {
      const fallbackId = settings.lastPlayedCollectionId;
      const target = collections.find((c) => c.id === fallbackId) || collections[0];
      playCollection(target);
      return;
    }
    if (audio.paused) {
      void audio.play().catch(() => setIsPlaying(false));
    } else {
      audio.pause();
    }
  }, [activeCollection, collections, playCollection, settings.lastPlayedCollectionId]);

  const seekTo = useCallback(
    (seconds: number) => {
      const audio = audioRef.current;
      if (!audio) return;
      const maxTime = duration || audio.duration || 0;
      const clamped = Math.max(0, Math.min(seconds, maxTime));
      audio.currentTime = clamped;
      setCurrentTime(clamped);
      if (activeCollection && activeTrack) {
        void flushBookmark(activeCollection.id, activeTrack.id, activeTrackIndex, clamped, false);
      }
    },
    [activeCollection, activeTrack, activeTrackIndex, duration, flushBookmark],
  );

  const jumpBy = useCallback(
    (deltaSeconds: number) => {
      const audio = audioRef.current;
      if (!audio) return;
      seekTo(audio.currentTime + deltaSeconds);
    },
    [seekTo],
  );

  const nextTrack = useCallback(() => {
    if (!activeCollection) return;
    if (activeTrackIndex + 1 < activeCollection.tracks.length) {
      selectTrack(activeTrackIndex + 1, isPlaying);
    }
  }, [activeCollection, activeTrackIndex, isPlaying, selectTrack]);

  const prevTrack = useCallback(() => {
    const audio = audioRef.current;
    if (!activeCollection || !audio) return;
    if (audio.currentTime > 4) {
      seekTo(0);
      return;
    }
    if (activeTrackIndex > 0) {
      selectTrack(activeTrackIndex - 1, isPlaying);
    } else {
      seekTo(0);
    }
  }, [activeCollection, activeTrackIndex, isPlaying, seekTo, selectTrack]);

  const setVolume = useCallback(
    (percent: number) => {
      const clamped = Math.max(0, Math.min(Math.round(percent), settings.maxVolumePercent, 100));
      setSettings((prev) => ({ ...prev, currentVolumePercent: clamped }));

      if (volumeSyncTimerRef.current) {
        window.clearTimeout(volumeSyncTimerRef.current);
      }
      volumeSyncTimerRef.current = window.setTimeout(async () => {
        try {
          const res = await fetch('/api/hardware/volume', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ volumePercent: clamped }),
          });
          if (res.ok) {
            const data = await res.json();
            if (data.hardware) setHardware(data.hardware);
          }
        } catch {
          // Non-blocking sync
        }
      }, 150);
    },
    [settings.maxVolumePercent],
  );

  const updateSettings = useCallback(async (patch: Partial<PlayerSettings>) => {
    setSettings((prev) => {
      const nextMax = typeof patch.maxVolumePercent === 'number' ? patch.maxVolumePercent : prev.maxVolumePercent;
      const rawVol = typeof patch.currentVolumePercent === 'number' ? patch.currentVolumePercent : prev.currentVolumePercent;
      return {
        ...prev,
        ...patch,
        maxVolumePercent: nextMax,
        currentVolumePercent: Math.min(rawVol, nextMax),
      };
    });

    const res = await fetch('/api/settings', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    if (res.ok) {
      const data = await res.json();
      if (data.settings) setSettings(data.settings);
      if (data.hardware) setHardware(data.hardware);
    }
  }, []);

  const setSleepPreset = useCallback((preset: 15 | 30 | 45 | 'end_of_track' | null) => {
    setFadeFactor(1);
    if (preset === null) {
      setSleepTimer(null);
      setSleepRemainingSec(null);
      return;
    }
    if (preset === 'end_of_track') {
      setSleepTimer({ type: 'end_of_track' });
      return;
    }
    setSleepTimer({
      type: 'duration',
      totalMinutes: preset,
      endsAtMs: Date.now() + preset * 60 * 1000,
    });
  }, []);

  const resetBookmark = useCallback(async (collectionId: string) => {
    const res = await fetch(`/api/collections/${encodeURIComponent(collectionId)}/bookmark`, {
      method: 'DELETE',
    });
    if (res.ok) {
      const data = await res.json();
      if (data.bookmarks) setBookmarks(data.bookmarks);
      if (data.settings) setSettings(data.settings);
    }
  }, []);

  const deleteCollection = useCallback(
    async (collectionId: string) => {
      if (activeCollectionId === collectionId && audioRef.current) {
        audioRef.current.pause();
        audioRef.current.src = '';
        setActiveCollectionId(null);
        setIsPlaying(false);
        setCurrentTime(0);
      }
      const res = await fetch(`/api/collections/${encodeURIComponent(collectionId)}`, {
        method: 'DELETE',
      });
      if (res.ok) {
        const data = await res.json();
        setCollections(data.collections || []);
        if (data.bookmarks) setBookmarks(data.bookmarks);
        if (data.settings) setSettings(data.settings);
      }
    },
    [activeCollectionId],
  );

  const value: PlayerContextValue = {
    loading,
    error,
    collections,
    bookmarks,
    settings,
    hardware,
    lanUrls,
    mediaDir,
    activeCollection,
    activeTrack,
    activeTrackIndex,
    isPlaying,
    isBuffering,
    audioError,
    currentTime,
    duration,
    sleepTimer,
    sleepRemainingSec,
    fadeFactor,
    refreshLibrary,
    playCollection,
    selectTrack,
    togglePlay,
    seekTo,
    jumpBy,
    nextTrack,
    prevTrack,
    setVolume,
    updateSettings,
    setSleepPreset,
    resetBookmark,
    deleteCollection,
  };

  return <PlayerContext.Provider value={value}>{children}</PlayerContext.Provider>;
}

export function usePlayer(): PlayerContextValue {
  const ctx = useContext(PlayerContext);
  if (!ctx) throw new Error('usePlayer must be used within PlayerProvider');
  return ctx;
}
