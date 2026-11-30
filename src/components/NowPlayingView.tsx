import { useState } from 'react';
import {
  ChevronLeft,
  ListMusic,
  Pause,
  Play,
  SkipBack,
  SkipForward,
  Volume1,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import { usePlayer } from '../context/PlayerContext.tsx';
import { formatClock } from '../utils/format.ts';
import { CoverArt } from './CoverArt.tsx';

interface NowPlayingViewProps {
  onBack: () => void;
}

export function NowPlayingView({ onBack }: NowPlayingViewProps) {
  const {
    activeCollection,
    activeTrack,
    activeTrackIndex,
    isPlaying,
    isBuffering,
    audioError,
    currentTime,
    duration,
    settings,
    togglePlay,
    seekTo,
    nextTrack,
    prevTrack,
    selectTrack,
    setVolume,
  } = usePlayer();

  const [showChapters, setShowChapters] = useState(false);

  if (!activeCollection || !activeTrack) {
    return null;
  }

  const effectiveDuration = duration > 0 ? duration : activeTrack.durationSec || 1;
  const progressPercent = Math.min(100, Math.max(0, (currentTime / effectiveDuration) * 100));
  const cappedVolume = Math.min(settings.currentVolumePercent, settings.maxVolumePercent);
  const hasPrev = activeTrackIndex > 0 || currentTime > 4;
  const hasNext = activeTrackIndex + 1 < activeCollection.tracks.length;

  const isPortraitForced = settings.kioskOrientation === 'portrait';
  const isLandscapeForced = settings.kioskOrientation === 'landscape';

  const volumeFillPercent =
    settings.maxVolumePercent > 0 ? Math.round((cappedVolume / settings.maxVolumePercent) * 100) : 0;

  return (
    <div className="relative flex min-h-dvh flex-col overflow-x-clip bg-[#FFF8EE] text-[#1F2238] dark:bg-[#13172B] dark:text-[#FFFDF7]">
      {/* Cozy Night Sky Glow Backdrop */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 overflow-hidden opacity-0 dark:opacity-100"
      >
        <div className="absolute left-1/4 top-12 h-80 w-80 rounded-full bg-[#FF8C3B]/10 blur-3xl" />
        <div className="absolute bottom-12 right-1/4 h-80 w-80 rounded-full bg-[#6366F1]/15 blur-3xl" />
        <svg className="h-full w-full opacity-35" xmlns="http://www.w3.org/2000/svg">
          <circle cx="10%" cy="20%" r="1.6" fill="#FFE082" />
          <circle cx="28%" cy="10%" r="1.1" fill="#FFFDF7" />
          <circle cx="76%" cy="15%" r="1.7" fill="#FFE082" />
          <circle cx="90%" cy="32%" r="1.3" fill="#A5B4FC" />
          <circle cx="15%" cy="72%" r="1.4" fill="#A5B4FC" />
          <circle cx="84%" cy="78%" r="1.6" fill="#FFE082" />
        </svg>
      </div>

      {/* Sticky Tactile Top Header */}
      <header className="sticky top-0 z-30 flex items-center justify-between gap-3 bg-[#FFF8EE]/90 px-4 py-3 backdrop-blur-md sm:px-6 dark:bg-[#13172B]/90">
        <button
          type="button"
          onClick={onBack}
          aria-label="Back to main shelf"
          className="font-display flex h-13 items-center gap-1.5 rounded-2xl border-2 border-[#EAD8C0] bg-[#FFFFFF] px-4 text-base font-bold text-[#1F2238] shadow-[0_4px_0_#DFCBB0] transition-all active:translate-y-[2px] active:shadow-[0_2px_0_#DFCBB0] dark:border-[#343E6E] dark:bg-[#1E2442] dark:text-[#FFFDF7] dark:shadow-[0_4px_0_#0A0D1C] dark:active:shadow-[0_2px_0_#0A0D1C]"
        >
          <ChevronLeft className="h-5 w-5" />
          <span className="whitespace-nowrap">Back</span>
        </button>

        <div className="min-w-0 flex-1 text-center">
          <p className="font-display truncate text-base font-bold tracking-wide text-[#1F2238] dark:text-[#FFFDF7]">
            {activeCollection.title}
          </p>
          <p className="font-mono-tabular truncate text-xs font-semibold text-[#646982] dark:text-[#B4BEE0]">
            {activeCollection.kind === 'audiobook' ? 'Chapter' : 'Track'} {activeTrackIndex + 1} of{' '}
            {activeCollection.tracks.length}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {activeCollection.tracks.length > 1 ? (
            <button
              type="button"
              onClick={() => setShowChapters(true)}
              aria-label="Show chapters"
              className="font-display flex h-13 items-center gap-2 rounded-2xl border-2 border-[#EAD8C0] bg-[#FFFFFF] px-3.5 text-sm font-bold text-[#1F2238] shadow-[0_4px_0_#DFCBB0] transition-all active:translate-y-[2px] active:shadow-[0_2px_0_#DFCBB0] dark:border-[#343E6E] dark:bg-[#1E2442] dark:text-[#FFFDF7] dark:shadow-[0_4px_0_#0A0D1C] dark:active:shadow-[0_2px_0_#0A0D1C]"
            >
              <ListMusic className="h-5 w-5 text-[#FF8C3B]" />
              <span className="hidden sm:inline">
                {activeCollection.kind === 'audiobook' ? 'Chapters' : 'Tracks'}
              </span>
            </button>
          ) : (
            <div className="w-13" aria-hidden="true" />
          )}
        </div>
      </header>

      {/* Main Responsive Stage: Portrait 5" stacked or Landscape side-by-side */}
      <main
        className={`relative z-10 mx-auto flex w-full max-w-5xl flex-1 flex-col justify-between gap-5 px-5 pb-7 pt-2 ${
          isPortraitForced
            ? ''
            : isLandscapeForced
              ? 'flex-row items-center gap-8'
              : 'md:flex-row md:items-center md:gap-10'
        }`}
      >
        {/* Illuminated Storybook Artwork Frame */}
        <div
          className={`flex items-center justify-center ${
            isPortraitForced ? 'w-full' : isLandscapeForced ? 'w-5/12' : 'w-full md:w-5/12'
          }`}
        >
          <div className="relative w-full max-w-[min(100%,calc(100dvh-9rem))] md:max-w-[min(460px,calc(100dvh-9rem))]">
            {isPlaying && (
              <div
                aria-hidden="true"
                className="absolute -inset-3 rounded-[34px] bg-gradient-to-br from-[#FF8C3B]/25 via-[#FFB84D]/15 to-[#818CF8]/25 blur-xl"
              />
            )}
            <div className="relative aspect-square w-full overflow-hidden rounded-[28px] border-2 border-[#EAD8C0] bg-[#FFFFFF] p-2 shadow-[0_10px_0_#DFCBB0] dark:border-[#3B467C] dark:bg-[#1E2442] dark:shadow-[0_10px_0_#0A0D1C]">
              <div className="h-full w-full overflow-hidden rounded-[20px]">
                <CoverArt
                  src={activeCollection.coverUrl}
                  title={activeCollection.title}
                  kind={activeCollection.kind}
                  className="h-full w-full"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Title, Chunky Scrubber, Toy-Box Controls & Safe Volume */}
        <div
          className={`flex flex-1 flex-col justify-center gap-5 ${
            isPortraitForced ? 'w-full' : isLandscapeForced ? 'w-7/12' : 'w-full md:w-7/12'
          }`}
        >
          <div className="text-center md:text-left">
            <h1 className="font-display text-balance text-2xl font-bold tracking-wide text-[#1F2238] sm:text-3xl dark:text-[#FFFDF7]">
              {activeTrack.title}
            </h1>
            <p className="mt-1 text-sm font-bold text-[#646982] dark:text-[#B4BEE0]">
              {activeCollection.author}
              {isBuffering ? ' · Loading audio…' : ''}
            </p>
            {audioError && (
              <p className="mt-2 text-sm font-bold text-rose-600 dark:text-rose-400">{audioError}</p>
            )}
          </div>

          {/* Chunky Scrub Bar */}
          <div>
            <input
              type="range"
              aria-label="Playback position"
              min={0}
              max={effectiveDuration}
              step={0.5}
              value={Math.min(currentTime, effectiveDuration)}
              onChange={(e) => seekTo(Number(e.target.value))}
              style={{
                background: `linear-gradient(to right, #FF8C3B 0%, #FFB84D ${progressPercent}%, rgba(129, 140, 248, 0.25) ${progressPercent}%)`,
              }}
              className="storybox-slider h-4 w-full rounded-full"
            />
            <div className="font-mono-tabular mt-2 flex items-center justify-between text-xs font-bold text-[#646982] dark:text-[#B4BEE0]">
              <span>{formatClock(currentTime)}</span>
              <span>-{formatClock(Math.max(0, effectiveDuration - currentTime))}</span>
            </div>
          </div>

          {/* Chunky Toy-Box 3D Transport Cluster */}
          <div className="flex items-center justify-center gap-5">
            <button
              type="button"
              onClick={prevTrack}
              disabled={!hasPrev}
              aria-label="Previous chapter"
              className="flex h-16 w-16 items-center justify-center rounded-2xl border-2 border-[#EAD8C0] bg-[#FFFFFF] text-[#1F2238] shadow-[0_5px_0_#DFCBB0] transition-all active:translate-y-[3px] active:shadow-[0_2px_0_#DFCBB0] disabled:opacity-40 disabled:active:translate-y-0 dark:border-[#3C487D] dark:bg-[#232B4E] dark:text-[#FFFDF7] dark:shadow-[0_5px_0_#0A0D1C] dark:active:shadow-[0_2px_0_#0A0D1C]"
            >
              <SkipBack className="h-7 w-7 fill-current" />
            </button>

            <button
              type="button"
              onClick={togglePlay}
              aria-label={isPlaying ? 'Pause' : 'Play'}
              className="flex h-22 w-22 items-center justify-center rounded-[26px] bg-[#FF8C3B] text-[#1A130B] shadow-[0_7px_0_#C2520B] transition-all active:translate-y-[4px] active:shadow-[0_3px_0_#C2520B]"
            >
              {isPlaying ? <Pause className="h-10 w-10 fill-current" /> : <Play className="ml-1 h-10 w-10 fill-current" />}
            </button>

            <button
              type="button"
              onClick={nextTrack}
              disabled={!hasNext}
              aria-label="Next chapter"
              className="flex h-16 w-16 items-center justify-center rounded-2xl border-2 border-[#EAD8C0] bg-[#FFFFFF] text-[#1F2238] shadow-[0_5px_0_#DFCBB0] transition-all active:translate-y-[3px] active:shadow-[0_2px_0_#DFCBB0] disabled:opacity-40 disabled:active:translate-y-0 dark:border-[#3C487D] dark:bg-[#232B4E] dark:text-[#FFFDF7] dark:shadow-[0_5px_0_#0A0D1C] dark:active:shadow-[0_2px_0_#0A0D1C]"
            >
              <SkipForward className="h-7 w-7 fill-current" />
            </button>
          </div>

          {/* Cozy Safe Volume Card */}
          <div className="rounded-[24px] border-2 border-[#EAD8C0] bg-[#FFFFFF] px-4 py-3.5 shadow-[0_5px_0_#DFCBB0] dark:border-[#343E6E] dark:bg-[#1E2442] dark:shadow-[0_5px_0_#0A0D1C]">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setVolume(cappedVolume === 0 ? Math.min(40, settings.maxVolumePercent) : 0)}
                aria-label={cappedVolume === 0 ? 'Unmute' : 'Mute'}
                className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border-2 border-[#EAD8C0] bg-[#FFF8EE] text-[#1F2238] transition-transform active:scale-95 dark:border-[#3C487D] dark:bg-[#14182E] dark:text-[#FFFDF7]"
              >
                {cappedVolume === 0 ? (
                  <VolumeX className="h-5 w-5 text-[#FF8C3B]" />
                ) : cappedVolume < 35 ? (
                  <Volume1 className="h-5 w-5 text-[#FFB84D]" />
                ) : (
                  <Volume2 className="h-5 w-5 text-[#2DD4BF]" />
                )}
              </button>

              <div className="flex-1">
                <input
                  type="range"
                  aria-label="Volume"
                  min={0}
                  max={settings.maxVolumePercent}
                  step={1}
                  value={cappedVolume}
                  onChange={(e) => setVolume(Number(e.target.value))}
                  style={{
                    background: `linear-gradient(to right, #2DD4BF 0%, #FFB84D ${volumeFillPercent}%, rgba(129, 140, 248, 0.25) ${volumeFillPercent}%)`,
                  }}
                  className="storybox-slider h-4 w-full rounded-full"
                />
              </div>

              <span className="font-mono-tabular w-12 text-right text-sm font-bold text-[#1F2238] dark:text-[#FFFDF7]">
                {cappedVolume}%
              </span>
            </div>
            <div className="mt-1.5 text-xs font-bold text-[#646982] dark:text-[#B4BEE0]">
              <span>Safe volume cap: {settings.maxVolumePercent}%</span>
            </div>
          </div>
        </div>
      </main>

      {/* Chapters / Track List Slide-Up Sheet */}
      {showChapters && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 backdrop-blur-sm sm:items-center sm:p-6"
          onClick={() => setShowChapters(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Chapters and Tracks"
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[80dvh] w-full max-w-lg flex-col rounded-t-[28px] border-2 border-[#EAD8C0] bg-[#FFFFFF] shadow-2xl sm:rounded-[28px] dark:border-[#343E6E] dark:bg-[#1E2442]"
          >
            <div className="flex items-center justify-between border-b-2 border-[#EAD8C0] px-6 py-4 dark:border-[#343E6E]">
              <h2 className="font-display text-xl font-bold text-[#1F2238] dark:text-[#FFFDF7]">
                {activeCollection.kind === 'audiobook' ? 'Chapters' : 'Tracks'}
              </h2>
              <button
                type="button"
                onClick={() => setShowChapters(false)}
                aria-label="Close chapter list"
                className="flex h-11 w-11 items-center justify-center rounded-2xl border-2 border-[#EAD8C0] text-[#646982] active:scale-95 dark:border-[#3C487D] dark:text-[#B4BEE0]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="overflow-y-auto p-3">
              {activeCollection.tracks.map((track, idx) => {
                const isCurrent = idx === activeTrackIndex;
                return (
                  <button
                    key={track.id}
                    type="button"
                    onClick={() => {
                      selectTrack(idx, true);
                      setShowChapters(false);
                    }}
                    className={`mb-2 flex min-h-[62px] w-full items-center justify-between gap-3 rounded-2xl border-2 px-4 py-3 text-left transition-all active:scale-[0.99] ${
                      isCurrent
                        ? 'border-[#FF8C3B]/60 bg-[#FF8C3B]/15 text-[#D95B14] dark:text-[#FFB84D]'
                        : 'border-transparent text-[#1F2238] hover:bg-[#FFF8EE] dark:text-[#FFFDF7] dark:hover:bg-[#14182E]'
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <span
                        className={`font-mono-tabular flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-xs font-bold ${
                          isCurrent
                            ? 'bg-[#FF8C3B] text-[#1A130B]'
                            : 'bg-[#FFF2DF] text-[#646982] dark:bg-[#13172B] dark:text-[#B4BEE0]'
                        }`}
                      >
                        {idx + 1}
                      </span>
                      <span className="font-display truncate text-base font-bold">{track.title}</span>
                    </div>
                    <span className="font-mono-tabular shrink-0 text-xs font-bold text-[#646982] dark:text-[#B4BEE0]">
                      {formatClock(track.durationSec)}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
