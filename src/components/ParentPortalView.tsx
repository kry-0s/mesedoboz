import React, { useRef, useState } from 'react';
import {
  ArrowLeft,
  Check,
  FolderSync,
  Headphones,
  ImagePlus,
  Moon,
  Pencil,
  Power,
  RotateCcw,
  Shield,
  Speaker,
  Trash2,
  Upload,
  Wifi,
  X,
} from 'lucide-react';
import { usePlayer } from '../context/PlayerContext.tsx';
import type { AudioOutputMode, Collection, CollectionKind, KioskOrientation } from '../types.ts';
import { formatClock, formatDurationSummary } from '../utils/format.ts';
import { CoverArt } from './CoverArt.tsx';

interface ParentPortalViewProps {
  onBackToKiosk: () => void;
}

export function ParentPortalView({ onBackToKiosk }: ParentPortalViewProps) {
  const {
    collections,
    bookmarks,
    settings,
    hardware,
    lanUrls,
    mediaDir,
    refreshLibrary,
    updateSettings,
    resetBookmark,
    deleteCollection,
  } = usePlayer();

  // Upload form state
  const [targetMode, setTargetMode] = useState<'new' | string>('new');
  const [newTitle, setNewTitle] = useState('');
  const [newAuthor, setNewAuthor] = useState('');
  const [newKind, setNewKind] = useState<CollectionKind>('audiobook');
  const [selectedAudioFiles, setSelectedAudioFiles] = useState<File[]>([]);
  const [selectedCoverFile, setSelectedCoverFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<{ loaded: number; total: number; percent: number } | null>(null);
  const [scanning, setScanning] = useState(false);
  const [statusBanner, setStatusBanner] = useState<{ kind: 'success' | 'error'; text: string } | null>(null);

  // Inline collection editing & delete confirmation state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editAuthor, setEditAuthor] = useState('');
  const [editKind, setEditKind] = useState<CollectionKind>('audiobook');
  const [editCoverFile, setEditCoverFile] = useState<File | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [confirmPowerOff, setConfirmPowerOff] = useState(false);
  const [poweringOff, setPoweringOff] = useState(false);

  const audioInputRef = useRef<HTMLInputElement | null>(null);
  const coverInputRef = useRef<HTMLInputElement | null>(null);

  const handlePowerOff = async () => {
    setPoweringOff(true);
    setConfirmPowerOff(false);
    setStatusBanner(null);
    try {
      const res = await fetch('/api/system/poweroff', { method: 'POST' });
      const data = (await res.json()) as { message?: string; error?: string };
      if (!res.ok) throw new Error(data.error || 'Could not trigger power off');
      setStatusBanner({
        kind: 'success',
        text: data.message || 'StoryBox is turning off. Wait until the green light stops blinking before unplugging.',
      });
    } catch (err) {
      setStatusBanner({
        kind: 'error',
        text: err instanceof Error ? err.message : 'Power off failed',
      });
    } finally {
      setPoweringOff(false);
    }
  };

  const handleFilesSelected = (files: FileList | null) => {
    if (!files) return;
    const accepted = Array.from(files).filter((f) => /\.(mp3|m4a|m4b|ogg|opus|wav|flac)$/i.test(f.name));
    if (accepted.length === 0) {
      setStatusBanner({
        kind: 'error',
        text: 'Please choose MP3, M4A, M4B, OGG, WAV, or FLAC audio files.',
      });
      return;
    }
    setSelectedAudioFiles((prev) => [...prev, ...accepted]);
    if (!newTitle && targetMode === 'new' && accepted[0]) {
      const cleanName = accepted[0].name.replace(/\.[^.]+$/, '').replace(/^\d+[\s._-]*/, '').replace(/[_-]+/g, ' ');
      setNewTitle(cleanName);
    }
    setStatusBanner(null);
  };

  const uploadRawBinary = (
    url: string,
    file: File,
    onProgress?: (loaded: number, total: number) => void,
  ): Promise<{ coverUrl?: string }> =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', url);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.upload.addEventListener('progress', (ev) => {
        if (ev.lengthComputable && onProgress) {
          onProgress(ev.loaded, ev.total);
        }
      });
      xhr.addEventListener('load', () => {
        let data: { error?: string; coverUrl?: string } = {};
        try {
          data = JSON.parse(xhr.responseText || '{}');
        } catch {
          // ignore non-json
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(data);
        } else {
          reject(new Error(data.error || 'Upload failed'));
        }
      });
      xhr.addEventListener('error', () => reject(new Error('Network error during upload')));
      xhr.send(file);
    });

  const handleUploadSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedAudioFiles.length === 0) {
      setStatusBanner({ kind: 'error', text: 'Select at least one audio file to upload.' });
      return;
    }

    const totalBytes = Math.max(
      1,
      selectedAudioFiles.reduce((acc, f) => acc + f.size, 0) + (selectedCoverFile ? selectedCoverFile.size : 0),
    );
    let completedBytes = 0;

    setUploading(true);
    setUploadProgress({ loaded: 0, total: totalBytes, percent: 0 });
    setStatusBanner(null);
    try {
      const initRes = await fetch('/api/upload/init', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          collectionId: targetMode,
          title: targetMode === 'new' ? newTitle.trim() || 'New Story' : '',
          author: targetMode === 'new' ? newAuthor.trim() || 'Parent Upload' : '',
          kind: newKind,
        }),
      });
      const initData = (await initRes.json()) as { collectionId?: string; error?: string };
      if (!initRes.ok || !initData.collectionId) {
        throw new Error(initData.error || 'Could not start upload');
      }
      const resolvedId = initData.collectionId;

      for (const file of selectedAudioFiles) {
        const url = `/api/upload/file?collectionId=${encodeURIComponent(resolvedId)}&filename=${encodeURIComponent(file.name)}`;
        await uploadRawBinary(url, file, (loaded) => {
          const overall = Math.min(totalBytes, completedBytes + loaded);
          const percent = Math.min(99, Math.round((overall / totalBytes) * 100));
          setUploadProgress({ loaded: overall, total: totalBytes, percent });
        });
        completedBytes += file.size;
      }

      let coverUrl: string | undefined;
      if (selectedCoverFile) {
        const covUrl = `/api/upload/cover?collectionId=${encodeURIComponent(resolvedId)}&filename=${encodeURIComponent(selectedCoverFile.name)}`;
        const covData = await uploadRawBinary(covUrl, selectedCoverFile);
        coverUrl = covData.coverUrl;
      }

      setUploadProgress({ loaded: totalBytes, total: totalBytes, percent: 100 });
      const finRes = await fetch('/api/upload/complete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          collectionId: resolvedId,
          title: targetMode === 'new' ? newTitle.trim() || 'New Story' : '',
          author: targetMode === 'new' ? newAuthor.trim() || 'Parent Upload' : '',
          kind: targetMode === 'new' ? newKind : undefined,
          coverUrl,
        }),
      });
      if (!finRes.ok) {
        const finErr = (await finRes.json().catch(() => ({}))) as { error?: string };
        throw new Error(finErr.error || 'Finalize failed');
      }

      const uploadedCount = selectedAudioFiles.length;
      setSelectedAudioFiles([]);
      setSelectedCoverFile(null);
      setNewTitle('');
      setNewAuthor('');
      await refreshLibrary(false);
      setStatusBanner({
        kind: 'success',
        text: `Added ${uploadedCount} audio file${uploadedCount > 1 ? 's' : ''} to your StoryBox shelf.`,
      });
    } catch (err) {
      setStatusBanner({
        kind: 'error',
        text: err instanceof Error ? err.message : 'Upload failed',
      });
    } finally {
      setUploading(false);
      setUploadProgress(null);
    }
  };

  const handleRescanFolder = async () => {
    setScanning(true);
    setStatusBanner(null);
    try {
      await refreshLibrary(true);
      setStatusBanner({ kind: 'success', text: 'Library folder rescanned and updated.' });
    } catch {
      setStatusBanner({ kind: 'error', text: 'Failed to rescan media folder.' });
    } finally {
      setScanning(false);
    }
  };

  const startEditing = (col: Collection) => {
    setEditingId(col.id);
    setEditTitle(col.title);
    setEditAuthor(col.author);
    setEditKind(col.kind);
    setEditCoverFile(null);
    setConfirmDeleteId(null);
  };

  const saveEdit = async (colId: string) => {
    setSavingEdit(true);
    try {
      const form = new FormData();
      form.append('title', editTitle.trim());
      form.append('author', editAuthor.trim());
      form.append('kind', editKind);
      if (editCoverFile) {
        form.append('coverFile', editCoverFile);
      }
      const res = await fetch(`/api/collections/${encodeURIComponent(colId)}`, {
        method: 'PATCH',
        body: form,
      });
      if (!res.ok) throw new Error('Update failed');
      await refreshLibrary(false);
      setEditingId(null);
      setStatusBanner({ kind: 'success', text: 'Story details updated.' });
    } catch (err) {
      setStatusBanner({ kind: 'error', text: err instanceof Error ? err.message : 'Update failed' });
    } finally {
      setSavingEdit(false);
    }
  };

  return (
    <div className="min-h-dvh bg-[#FAF8F5] text-[#1E242B] dark:bg-[#11161D] dark:text-[#F2EFE9]">
      {/* Clean 3-Zone Top Bar */}
      <header className="sticky top-0 z-30 border-b border-[#E7E2DA] bg-[#FFFFFF]/92 px-6 py-4 backdrop-blur-md dark:border-[#26303E] dark:bg-[#1A222D]/92">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-8">
          <span className="font-display shrink-0 text-lg font-bold tracking-tight whitespace-nowrap">
            StoryBox Parent
          </span>

          <nav className="hidden items-center gap-6 text-sm font-medium text-[#5C6672] md:flex dark:text-[#9AA5B4]">
            <a href="#upload" className="hover:text-[#1E242B] whitespace-nowrap shrink-0 dark:hover:text-[#F2EFE9]">
              Upload Audio
            </a>
            <a href="#safety" className="hover:text-[#1E242B] whitespace-nowrap shrink-0 dark:hover:text-[#F2EFE9]">
              Safety &amp; HAT
            </a>
            <a href="#library" className="hover:text-[#1E242B] whitespace-nowrap shrink-0 dark:hover:text-[#F2EFE9]">
              Library
            </a>
          </nav>

          <div className="flex items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={onBackToKiosk}
              className="flex h-11 items-center gap-2 rounded-xl bg-[#1E242B] px-4 text-sm font-semibold text-white transition-colors hover:bg-[#313A44] whitespace-nowrap shrink-0 dark:bg-[#E07A3F] dark:text-[#11161D] dark:hover:bg-[#ec8c54]"
            >
              <ArrowLeft className="h-4 w-4" />
              <span>Kid Player</span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-8 px-4 py-8 sm:px-6">
        {statusBanner && (
          <div
            role="status"
            className={`flex items-center justify-between gap-4 rounded-2xl border px-4 py-3 text-sm font-medium ${
              statusBanner.kind === 'success'
                ? 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-200'
                : 'border-rose-300 bg-rose-50 text-rose-900 dark:border-rose-800 dark:bg-rose-950/60 dark:text-rose-200'
            }`}
          >
            <span>{statusBanner.text}</span>
            <button
              type="button"
              onClick={() => setStatusBanner(null)}
              aria-label="Dismiss message"
              className="rounded-lg p-1 hover:bg-black/5 dark:hover:bg-white/10"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        {/* Top 2-Column Workspace: Upload + Safety/WM8960 */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          {/* Upload & Folder Scan */}
          <section
            id="upload"
            className="rounded-3xl border border-[#E7E2DA] bg-[#FFFFFF] p-6 lg:col-span-7 dark:border-[#26303E] dark:bg-[#1A222D]"
          >
            <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 className="font-display text-2xl font-bold tracking-tight">Add Stories &amp; Music</h1>
                <p className="mt-1 text-sm text-[#5C6672] dark:text-[#9AA5B4]">
                  Upload MP3, M4B, M4A, OGG, or WAV files over Wi-Fi, or rescan the Pi folder.
                </p>
              </div>
              <button
                type="button"
                onClick={handleRescanFolder}
                disabled={scanning}
                className="flex h-11 items-center gap-2 rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-4 text-sm font-semibold text-[#1E242B] hover:bg-[#F3EFE9] disabled:opacity-60 dark:border-[#26303E] dark:bg-[#11161D] dark:text-[#F2EFE9]"
              >
                <FolderSync className={`h-4 w-4 ${scanning ? 'animate-spin' : ''}`} />
                <span>{scanning ? 'Scanning…' : 'Scan Folder'}</span>
              </button>
            </div>

            <form onSubmit={handleUploadSubmit} className="space-y-4">
              {/* Dropzone */}
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragActive(true);
                }}
                onDragLeave={() => setDragActive(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragActive(false);
                  handleFilesSelected(e.dataTransfer.files);
                }}
                onClick={() => audioInputRef.current?.click()}
                className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-6 text-center transition-colors ${
                  dragActive
                    ? 'border-[#F06423] bg-[#F06423]/5 dark:border-[#E07A3F]'
                    : 'border-[#E7E2DA] bg-[#FAF8F5] hover:border-[#C7BFB3] dark:border-[#26303E] dark:bg-[#11161D]'
                }`}
              >
                <Upload className="mb-2 h-7 w-7 text-[#F06423] dark:text-[#E07A3F]" />
                <p className="text-sm font-semibold">Drop audio chapters or songs here</p>
                <p className="mt-1 text-xs text-[#5C6672] dark:text-[#9AA5B4]">
                  Supports MP3, M4B, M4A, OGG, WAV, FLAC · Multiple files allowed
                </p>
                <input
                  ref={audioInputRef}
                  type="file"
                  multiple
                  accept="audio/*,.mp3,.m4a,.m4b,.ogg,.opus,.wav,.flac"
                  onChange={(e) => handleFilesSelected(e.target.files)}
                  className="hidden"
                />
              </div>

              {selectedAudioFiles.length > 0 && (
                <div className="rounded-2xl border border-[#E7E2DA] bg-[#FAF8F5] p-3 text-xs dark:border-[#26303E] dark:bg-[#11161D]">
                  <div className="mb-1.5 flex items-center justify-between font-semibold">
                    <span>{selectedAudioFiles.length} file(s) ready to upload</span>
                    <button
                      type="button"
                      onClick={() => setSelectedAudioFiles([])}
                      className="text-[#F06423] hover:underline dark:text-[#E07A3F]"
                    >
                      Clear
                    </button>
                  </div>
                  <ul className="max-h-28 space-y-1 overflow-y-auto text-[#5C6672] dark:text-[#9AA5B4]">
                    {selectedAudioFiles.map((f, idx) => (
                      <li key={`${f.name}-${idx}`} className="truncate">
                        {f.name}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Destination & Metadata */}
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-[#5C6672] dark:text-[#9AA5B4]">
                  Add to
                </label>
                <select
                  value={targetMode}
                  onChange={(e) => setTargetMode(e.target.value)}
                  className="h-11 w-full rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3 text-sm font-medium focus:outline-none focus:ring-2 focus:ring-[#F06423] dark:border-[#26303E] dark:bg-[#11161D]"
                >
                  <option value="new">Create a new Book or Album</option>
                  {collections.map((c) => (
                    <option key={c.id} value={c.id}>
                      Existing: {c.title}
                    </option>
                  ))}
                </select>
              </div>

              {targetMode === 'new' && (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label className="mb-1.5 block text-xs font-semibold text-[#5C6672] dark:text-[#9AA5B4]">
                      Book / Album Title
                    </label>
                    <input
                      type="text"
                      value={newTitle}
                      onChange={(e) => setNewTitle(e.target.value)}
                      placeholder="e.g. Winnie the Pooh"
                      className="h-11 w-full rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3 text-sm focus:outline-none focus:ring-2 focus:ring-[#F06423] dark:border-[#26303E] dark:bg-[#11161D]"
                    />
                  </div>
                  <div>
                    <label className="mb-1.5 block text-xs font-semibold text-[#5C6672] dark:text-[#9AA5B4]">
                      Author / Artist
                    </label>
                    <input
                      type="text"
                      value={newAuthor}
                      onChange={(e) => setNewAuthor(e.target.value)}
                      placeholder="e.g. A. A. Milne"
                      className="h-11 w-full rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3 text-sm focus:outline-none focus:ring-2 focus:ring-[#F06423] dark:border-[#26303E] dark:bg-[#11161D]"
                    />
                  </div>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3">
                {targetMode === 'new' && (
                  <div className="flex items-center gap-1 rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] p-1 dark:border-[#26303E] dark:bg-[#11161D]">
                    {(['audiobook', 'music'] as const).map((kindOption) => (
                      <button
                        key={kindOption}
                        type="button"
                        onClick={() => setNewKind(kindOption)}
                        className={`rounded-lg px-3 py-1.5 text-xs font-semibold capitalize transition-colors ${
                          newKind === kindOption
                            ? 'bg-[#FFFFFF] text-[#1E242B] shadow-sm dark:bg-[#26303E] dark:text-[#F2EFE9]'
                            : 'text-[#5C6672] dark:text-[#9AA5B4]'
                        }`}
                      >
                        {kindOption === 'audiobook' ? 'Audiobook' : 'Music'}
                      </button>
                    ))}
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => coverInputRef.current?.click()}
                  className="flex h-10 items-center gap-2 rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3.5 text-xs font-semibold text-[#1E242B] hover:bg-[#F3EFE9] dark:border-[#26303E] dark:bg-[#11161D] dark:text-[#F2EFE9]"
                >
                  <ImagePlus className="h-4 w-4" />
                  <span>{selectedCoverFile ? selectedCoverFile.name : 'Optional Cover Art'}</span>
                </button>
                <input
                  ref={coverInputRef}
                  type="file"
                  accept="image/*"
                  onChange={(e) => setSelectedCoverFile(e.target.files?.[0] || null)}
                  className="hidden"
                />
              </div>

              {uploading && uploadProgress && (
                <div className="rounded-2xl border border-[#E7E2DA] bg-[#FAF8F5] p-3.5 dark:border-[#26303E] dark:bg-[#11161D]">
                  <div className="flex items-center justify-between text-xs font-semibold">
                    <span className="text-[#5C6672] dark:text-[#9AA5B4]">
                      {uploadProgress.percent >= 100
                        ? 'Saving & scanning audio…'
                        : uploadProgress.total > 0
                          ? `Uploading (${(uploadProgress.loaded / (1024 * 1024)).toFixed(1)} / ${(uploadProgress.total / (1024 * 1024)).toFixed(1)} MB)`
                          : 'Starting upload…'}
                    </span>
                    <span className="font-mono-tabular text-[#F06423] dark:text-[#E07A3F]">
                      {uploadProgress.percent}%
                    </span>
                  </div>
                  <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-[#E7E2DA] dark:bg-[#26303E]">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-[#FF8C3B] to-[#FFB84D] transition-all duration-150"
                      style={{ width: `${uploadProgress.percent}%` }}
                    />
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={uploading || selectedAudioFiles.length === 0}
                className="flex h-12 w-full items-center justify-center rounded-2xl bg-[#F06423] text-sm font-bold text-white transition-opacity hover:opacity-95 disabled:opacity-50 dark:bg-[#E07A3F]"
              >
                {uploading ? 'Uploading to StoryBox…' : 'Upload to Shelf'}
              </button>
            </form>

            {mediaDir && (
              <p className="mt-4 truncate text-xs text-[#5C6672] dark:text-[#9AA5B4]">
                Local media folder: <span className="font-mono-tabular">{mediaDir}</span>
              </p>
            )}
          </section>

          {/* Safety, Volume Cap & WM8960 Hardware Controls */}
          <section
            id="safety"
            className="flex flex-col justify-between rounded-3xl border border-[#E7E2DA] bg-[#FFFFFF] p-6 lg:col-span-5 dark:border-[#26303E] dark:bg-[#1A222D]"
          >
            <div className="space-y-6">
              <div className="flex items-center gap-3">
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#F06423]/10 text-[#F06423] dark:bg-[#E07A3F]/15 dark:text-[#E07A3F]">
                  <Shield className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="font-display text-xl font-bold">Hearing Safety &amp; HAT</h2>
                  <p className="text-xs text-[#5C6672] dark:text-[#9AA5B4]">
                    Enforced on the touchscreen and WM8960 mixer
                  </p>
                </div>
              </div>

              {/* Max Volume Cap */}
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <label htmlFor="max-volume-cap" className="text-sm font-semibold">
                    Max Volume Limit
                  </label>
                  <span className="font-mono-tabular text-base font-bold text-[#F06423] dark:text-[#E07A3F]">
                    {settings.maxVolumePercent}%
                  </span>
                </div>
                <input
                  id="max-volume-cap"
                  type="range"
                  min={15}
                  max={100}
                  step={5}
                  value={settings.maxVolumePercent}
                  onChange={(e) => void updateSettings({ maxVolumePercent: Number(e.target.value) })}
                  style={{
                    background: `linear-gradient(to right, #F06423 ${settings.maxVolumePercent}%, rgba(140, 134, 125, 0.25) ${settings.maxVolumePercent}%)`,
                  }}
                  className="storybox-slider h-3 w-full rounded-full"
                />
                <p className="mt-2 text-xs text-[#5C6672] dark:text-[#9AA5B4]">
                  Recommended 55%–70% for kid headphones. Current player volume ({settings.currentVolumePercent}%) automatically clamps below this cap.
                </p>
              </div>

              {/* WM8960 Output Routing */}
              <div>
                <label className="mb-2 block text-sm font-semibold">WM8960 Audio Output</label>
                <div className="grid grid-cols-3 gap-2">
                  {(
                    [
                      { id: 'auto', label: 'Auto', icon: Shield },
                      { id: 'headphone', label: '3.5mm Jack', icon: Headphones },
                      { id: 'speaker', label: 'Speaker HAT', icon: Speaker },
                    ] as const
                  ).map((opt) => {
                    const Icon = opt.icon;
                    const active = settings.audioOutput === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => void updateSettings({ audioOutput: opt.id as AudioOutputMode })}
                        className={`flex h-12 flex-col items-center justify-center gap-0.5 rounded-xl border text-xs font-semibold transition-colors ${
                          active
                            ? 'border-[#F06423] bg-[#F06423]/10 text-[#F06423] dark:border-[#E07A3F] dark:bg-[#E07A3F]/15 dark:text-[#E07A3F]'
                            : 'border-[#E7E2DA] bg-[#FAF8F5] text-[#5C6672] dark:border-[#26303E] dark:bg-[#11161D] dark:text-[#9AA5B4]'
                        }`}
                      >
                        <Icon className="h-3.5 w-3.5" />
                        <span>{opt.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Display Orientation & Night Mode */}
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-[#5C6672] dark:text-[#9AA5B4]">
                    5&quot; Display Layout
                  </label>
                  <select
                    value={settings.kioskOrientation}
                    onChange={(e) => void updateSettings({ kioskOrientation: e.target.value as KioskOrientation })}
                    className="h-11 w-full rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3 text-sm font-medium dark:border-[#26303E] dark:bg-[#11161D]"
                  >
                    <option value="auto">Auto-detect</option>
                    <option value="portrait">Portrait (720×1280)</option>
                    <option value="landscape">Landscape (1280×720)</option>
                  </select>
                </div>

                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-[#5C6672] dark:text-[#9AA5B4]">
                    Bedtime Theme
                  </label>
                  <button
                    type="button"
                    onClick={() => void updateSettings({ nightMode: !settings.nightMode })}
                    className="flex h-11 w-full items-center justify-between rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3.5 text-sm font-medium dark:border-[#26303E] dark:bg-[#11161D]"
                  >
                    <span className="flex items-center gap-2">
                      <Moon className="h-4 w-4" />
                      <span>Night Mode</span>
                    </span>
                    <span className="text-xs font-bold text-[#F06423] dark:text-[#E07A3F]">
                      {settings.nightMode ? 'ON' : 'OFF'}
                    </span>
                  </button>
                </div>
              </div>
            </div>

            {/* Hardware & Wi-Fi Readout */}
            <div className="mt-6 space-y-1.5 border-t border-[#E7E2DA] pt-4 text-xs text-[#5C6672] dark:border-[#26303E] dark:text-[#9AA5B4]">
              <div className="flex items-center justify-between">
                <span>Audio Hardware</span>
                <span className="font-medium text-[#1E242B] dark:text-[#F2EFE9]">
                  {hardware?.wm8960Detected
                    ? `WM8960 ALSA Card ${hardware.cardIndex}`
                    : `Software Gain (${hardware?.platform || 'preview'})`}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1">
                  <Wifi className="h-3.5 w-3.5" />
                  <span>Parent Portal URL</span>
                </span>
                <span className="font-mono-tabular truncate text-[#1E242B] dark:text-[#F2EFE9]">
                  {lanUrls[0] || `${window.location.origin}/parent`}
                </span>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E7E2DA] pt-3 dark:border-[#26303E]">
                <div>
                  <p className="font-semibold text-[#1E242B] dark:text-[#F2EFE9]">Device Power</p>
                  <p className="text-[11px] text-[#5C6672] dark:text-[#9AA5B4]">
                    Safe shutdown before unplugging
                  </p>
                </div>
                {confirmPowerOff ? (
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={poweringOff}
                      onClick={() => void handlePowerOff()}
                      className="flex h-9 items-center gap-1.5 rounded-xl bg-rose-600 px-3 text-xs font-bold text-white"
                    >
                      <Power className="h-3.5 w-3.5" />
                      <span>{poweringOff ? 'Stopping...' : 'Confirm Turn Off'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmPowerOff(false)}
                      className="flex h-9 items-center rounded-xl border border-[#E7E2DA] px-2.5 text-xs font-semibold dark:border-[#26303E]"
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={poweringOff}
                    onClick={() => setConfirmPowerOff(true)}
                    className="flex h-9 items-center gap-1.5 rounded-xl border border-rose-300/70 bg-rose-50 px-3 text-xs font-semibold text-rose-700 hover:bg-rose-100 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-300 dark:hover:bg-rose-950/70"
                  >
                    <Power className="h-3.5 w-3.5" />
                    <span>Turn Off StoryBox</span>
                  </button>
                )}
              </div>
            </div>
          </section>
        </div>

        {/* Library Manager */}
        <section
          id="library"
          className="rounded-3xl border border-[#E7E2DA] bg-[#FFFFFF] p-6 dark:border-[#26303E] dark:bg-[#1A222D]"
        >
          <div className="mb-5 flex items-center justify-between gap-4">
            <div>
              <h2 className="font-display text-xl font-bold">Shelf Library ({collections.length})</h2>
              <p className="text-sm text-[#5C6672] dark:text-[#9AA5B4]">
                Rename stories, swap cover artwork, reset saved bookmarks, or remove albums.
              </p>
            </div>
          </div>

          {collections.length === 0 ? (
            <p className="py-8 text-center text-sm text-[#5C6672] dark:text-[#9AA5B4]">
              No audiobooks or albums found yet. Upload audio files above to get started.
            </p>
          ) : (
            <div className="divide-y divide-[#E7E2DA] dark:divide-[#26303E]">
              {collections.map((col) => {
                const bm = bookmarks[col.id];
                const isEditing = editingId === col.id;
                const isConfirmDelete = confirmDeleteId === col.id;

                return (
                  <div key={col.id} className="py-4 first:pt-0 last:pb-0">
                    {isEditing ? (
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-12 sm:items-end">
                        <div className="sm:col-span-4">
                          <label className="mb-1 block text-xs font-semibold text-[#5C6672]">Title</label>
                          <input
                            type="text"
                            value={editTitle}
                            onChange={(e) => setEditTitle(e.target.value)}
                            className="h-10 w-full rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3 text-sm dark:border-[#26303E] dark:bg-[#11161D]"
                          />
                        </div>
                        <div className="sm:col-span-3">
                          <label className="mb-1 block text-xs font-semibold text-[#5C6672]">Author</label>
                          <input
                            type="text"
                            value={editAuthor}
                            onChange={(e) => setEditAuthor(e.target.value)}
                            className="h-10 w-full rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3 text-sm dark:border-[#26303E] dark:bg-[#11161D]"
                          />
                        </div>
                        <div className="sm:col-span-2">
                          <label className="mb-1 block text-xs font-semibold text-[#5C6672]">Type</label>
                          <select
                            value={editKind}
                            onChange={(e) => setEditKind(e.target.value as CollectionKind)}
                            className="h-10 w-full rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-2 text-sm dark:border-[#26303E] dark:bg-[#11161D]"
                          >
                            <option value="audiobook">Audiobook</option>
                            <option value="music">Music</option>
                          </select>
                        </div>
                        <div className="flex items-center gap-2 sm:col-span-3 sm:justify-end">
                          <label className="flex h-10 cursor-pointer items-center gap-1.5 rounded-xl border border-[#E7E2DA] bg-[#FAF8F5] px-3 text-xs font-semibold dark:border-[#26303E] dark:bg-[#11161D]">
                            <ImagePlus className="h-4 w-4" />
                            <span>{editCoverFile ? 'Cover set' : 'Cover'}</span>
                            <input
                              type="file"
                              accept="image/*"
                              onChange={(e) => setEditCoverFile(e.target.files?.[0] || null)}
                              className="hidden"
                            />
                          </label>
                          <button
                            type="button"
                            disabled={savingEdit}
                            onClick={() => void saveEdit(col.id)}
                            className="flex h-10 items-center gap-1 rounded-xl bg-[#F06423] px-3.5 text-xs font-bold text-white"
                          >
                            <Check className="h-4 w-4" />
                            <span>Save</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#E7E2DA] dark:border-[#26303E]"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center justify-between gap-4">
                        <div className="flex min-w-0 flex-1 items-center gap-3.5">
                          <div className="h-14 w-14 shrink-0 overflow-hidden rounded-xl border border-[#E7E2DA] dark:border-[#26303E]">
                            <CoverArt src={col.coverUrl} title={col.title} kind={col.kind} className="h-full w-full" />
                          </div>
                          <div className="min-w-0 flex-1">
                            <h3 className="font-display truncate text-base font-bold">{col.title}</h3>
                            <p className="mt-0.5 truncate text-xs text-[#5C6672] dark:text-[#9AA5B4]">
                              {col.author} · {col.kind === 'audiobook' ? 'Audiobook' : 'Music'} ·{' '}
                              {col.tracks.length} {col.tracks.length === 1 ? 'track' : 'tracks'} ·{' '}
                              <span className="font-mono-tabular">{formatDurationSummary(col.totalDurationSec)}</span>
                              {bm && !bm.completed
                                ? ` · Saved at Ch ${bm.trackIndex + 1} (${formatClock(bm.positionSec)})`
                                : ''}
                            </p>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 shrink-0">
                          {bm && (
                            <button
                              type="button"
                              onClick={() => void resetBookmark(col.id)}
                              className="flex h-9 items-center gap-1.5 rounded-xl border border-[#E7E2DA] px-3 text-xs font-semibold text-[#5C6672] hover:bg-[#FAF8F5] dark:border-[#26303E] dark:text-[#9AA5B4] dark:hover:bg-[#11161D]"
                            >
                              <RotateCcw className="h-3.5 w-3.5" />
                              <span>Reset Bookmark</span>
                            </button>
                          )}

                          <button
                            type="button"
                            onClick={() => startEditing(col)}
                            className="flex h-9 items-center gap-1.5 rounded-xl border border-[#E7E2DA] px-3 text-xs font-semibold text-[#1E242B] hover:bg-[#FAF8F5] dark:border-[#26303E] dark:text-[#F2EFE9] dark:hover:bg-[#11161D]"
                          >
                            <Pencil className="h-3.5 w-3.5" />
                            <span>Edit</span>
                          </button>

                          {isConfirmDelete ? (
                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => {
                                  void deleteCollection(col.id);
                                  setConfirmDeleteId(null);
                                }}
                                className="flex h-9 items-center rounded-xl bg-rose-600 px-3 text-xs font-bold text-white"
                              >
                                Confirm Delete
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteId(null)}
                                className="flex h-9 items-center rounded-xl border border-[#E7E2DA] px-2.5 text-xs font-semibold dark:border-[#26303E]"
                              >
                                Cancel
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(col.id)}
                              aria-label={`Delete ${col.title}`}
                              className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#E7E2DA] text-rose-600 hover:bg-rose-50 dark:border-[#26303E] dark:text-rose-400 dark:hover:bg-rose-950/40"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
