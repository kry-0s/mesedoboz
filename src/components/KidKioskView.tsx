import { useMemo, useState } from 'react';
import { BookOpen, Pause, Play, Power } from 'lucide-react';
import { usePlayer } from '../context/PlayerContext.tsx';
import type { Collection } from '../types.ts';
import { formatClock, formatDurationSummary } from '../utils/format.ts';
import { CoverArt } from './CoverArt.tsx';
import { NowPlayingView } from './NowPlayingView.tsx';
import { ParentConnectModal } from './ParentConnectModal.tsx';

interface KidKioskViewProps {
  onNavigateParent: () => void;
}

const TILE_THEMES = [
  {
    card: 'bg-[#FFF5E8] border-[#F3C68F] shadow-[0_6px_0_#E3AE72] dark:bg-[#25213D] dark:border-[#F59E0B]/45 dark:shadow-[0_6px_0_#0B0D1D]',
    accent: 'text-[#D95B14] dark:text-[#FFB84D]',
    bar: 'bg-[#F06423] dark:bg-[#FFB84D]',
  },
  {
    card: 'bg-[#EBFAF7] border-[#99E2D4] shadow-[0_6px_0_#79CBB9] dark:bg-[#192A3E] dark:border-[#2DD4BF]/45 dark:shadow-[0_6px_0_#0B0D1D]',
    accent: 'text-[#0F766E] dark:text-[#5EEAD4]',
    bar: 'bg-[#0D9488] dark:bg-[#2DD4BF]',
  },
  {
    card: 'bg-[#FFF0F3] border-[#F9B4C4] shadow-[0_6px_0_#E090A3] dark:bg-[#2B203B] dark:border-[#FB7185]/45 dark:shadow-[0_6px_0_#0B0D1D]',
    accent: 'text-[#BE123C] dark:text-[#FDA4AF]',
    bar: 'bg-[#E11D48] dark:bg-[#FB7185]',
  },
  {
    card: 'bg-[#F0F2FF] border-[#B6C0FA] shadow-[0_6px_0_#94A1E6] dark:bg-[#1E2547] dark:border-[#818CF8]/50 dark:shadow-[0_6px_0_#0B0D1D]',
    accent: 'text-[#4338CA] dark:text-[#A5B4FC]',
    bar: 'bg-[#4F46E5] dark:bg-[#818CF8]',
  },
];

function SoundWaveBars() {
  return (
    <span className="inline-flex h-3.5 items-end gap-0.5" aria-hidden="true">
      <span className="storybox-eq-bar h-3.5 w-1 rounded-full bg-current" style={{ animationDelay: '0ms' }} />
      <span className="storybox-eq-bar h-2.5 w-1 rounded-full bg-current" style={{ animationDelay: '180ms' }} />
      <span className="storybox-eq-bar h-3 w-1 rounded-full bg-current" style={{ animationDelay: '340ms' }} />
    </span>
  );
}

export function KidKioskView({ onNavigateParent }: KidKioskViewProps) {
  const {
    loading,
    error,
    collections,
    bookmarks,
    settings,
    activeCollection,
    activeTrackIndex,
    currentTime,
    isPlaying,
    playCollection,
    togglePlay,
    refreshLibrary,
  } = usePlayer();

  const [inNowPlaying, setInNowPlaying] = useState(false);
  const [showParentModal, setShowParentModal] = useState(false);
  const [showPowerModal, setShowPowerModal] = useState(false);
  const [poweringOff, setPoweringOff] = useState(false);
  const [poweredOff, setPoweredOff] = useState(false);

  const resumeCandidate = useMemo(() => {
    const preferredId = settings.lastPlayedCollectionId;
    if (preferredId) {
      const col = collections.find((c) => c.id === preferredId);
      const bm = bookmarks[preferredId];
      if (col && bm && !bm.completed) {
        return { collection: col, bookmark: bm };
      }
    }
    const recent = Object.values(bookmarks)
      .filter((b) => !b.completed && (b.positionSec > 0 || b.trackIndex > 0))
      .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))[0];

    if (recent) {
      const col = collections.find((c) => c.id === recent.collectionId);
      if (col) return { collection: col, bookmark: recent };
    }
    return null;
  }, [collections, bookmarks, settings.lastPlayedCollectionId]);

  const fallbackCandidate = useMemo(() => {
    if (activeCollection) {
      return {
        collection: activeCollection,
        bookmark: bookmarks[activeCollection.id] || null,
      };
    }
    if (resumeCandidate) return resumeCandidate;
    if (collections.length > 0) {
      return {
        collection: collections[0],
        bookmark: bookmarks[collections[0].id] || null,
      };
    }
    return null;
  }, [activeCollection, resumeCandidate, collections, bookmarks]);

  const handleOpenCollection = (col: Collection) => {
    if (activeCollection?.id === col.id) {
      setInNowPlaying(true);
      return;
    }
    playCollection(col);
    setInNowPlaying(true);
  };

  const handlePowerOff = async () => {
    if (poweringOff) return;
    setPoweringOff(true);
    setShowPowerModal(false);
    if (isPlaying) {
      togglePlay();
    }
    try {
      await fetch('/api/system/poweroff', { method: 'POST' });
    } catch {
      // ignore network drop during halt
    } finally {
      setPoweringOff(false);
      setPoweredOff(true);
    }
  };

  if (inNowPlaying && activeCollection) {
    return <NowPlayingView onBack={() => setInNowPlaying(false)} />;
  }

  const gridColsClass =
    settings.kioskOrientation === 'portrait'
      ? 'grid-cols-2'
      : settings.kioskOrientation === 'landscape'
        ? 'grid-cols-3'
        : 'grid-cols-2 sm:grid-cols-3';

  const getBookmarkPercent = (col: Collection): number => {
    const bm = bookmarks[col.id];
    if (!bm || col.tracks.length === 0) return 0;
    if (bm.completed) return 100;
    const totalDur = col.totalDurationSec || col.tracks.reduce((acc, t) => acc + (t.durationSec || 30), 0);
    if (totalDur <= 0) return 0;
    let elapsed = bm.positionSec;
    for (let i = 0; i < bm.trackIndex && i < col.tracks.length; i++) {
      elapsed += col.tracks[i].durationSec || 30;
    }
    return Math.min(98, Math.max(4, Math.round((elapsed / totalDur) * 100)));
  };

  const getLivePercent = (col: Collection): number => {
    if (activeCollection?.id === col.id && col.tracks.length > 0) {
      const totalDur = col.totalDurationSec || col.tracks.reduce((acc, t) => acc + (t.durationSec || 30), 0);
      if (totalDur <= 0) return 0;
      let elapsed = currentTime;
      for (let i = 0; i < activeTrackIndex && i < col.tracks.length; i++) {
        elapsed += col.tracks[i].durationSec || 30;
      }
      return Math.min(98, Math.max(4, Math.round((elapsed / totalDur) * 100)));
    }
    return getBookmarkPercent(col);
  };

  const isHeaderActive = Boolean(fallbackCandidate && activeCollection?.id === fallbackCandidate.collection.id);
  const isHeaderPlaying = isHeaderActive && isPlaying;
  const hasHeaderResume = Boolean(
    isHeaderActive || (fallbackCandidate?.bookmark && !fallbackCandidate.bookmark.completed),
  );

  const headerKicker = isHeaderPlaying
    ? 'Now Playing'
    : hasHeaderResume
      ? 'Continue Listening'
      : 'Up Next';

  const headerButtonLabel = isHeaderPlaying ? 'Pause' : hasHeaderResume ? 'Resume' : 'Play';

  return (
    <div className="relative flex min-h-dvh flex-col overflow-x-clip bg-[#FFF8EE] text-[#1F2238] dark:bg-[#13172B] dark:text-[#FFFDF7]">
      {/* Subtle Starlight Night Sky Wash & Twinkling Stars */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 overflow-hidden opacity-0 dark:opacity-100"
      >
        <div className="absolute -left-24 -top-24 h-80 w-80 rounded-full bg-[#3B429F]/20 blur-3xl" />
        <div className="absolute -right-24 top-1/3 h-96 w-96 rounded-full bg-[#FF8C3B]/10 blur-3xl" />
        <svg className="h-full w-full opacity-35" xmlns="http://www.w3.org/2000/svg">
          <circle cx="8%" cy="18%" r="1.5" fill="#FFE082" />
          <circle cx="22%" cy="9%" r="1" fill="#FFFDF7" />
          <circle cx="44%" cy="22%" r="1.4" fill="#A5B4FC" />
          <circle cx="71%" cy="12%" r="1.8" fill="#FFE082" />
          <circle cx="91%" cy="24%" r="1.2" fill="#FFFDF7" />
          <circle cx="14%" cy="56%" r="1.4" fill="#A5B4FC" />
          <circle cx="86%" cy="62%" r="1.6" fill="#FFE082" />
          <circle cx="33%" cy="84%" r="1.2" fill="#FFFDF7" />
          <circle cx="65%" cy="89%" r="1.5" fill="#A5B4FC" />
        </svg>
      </div>

      {/* Sticky Storybook Deck Header */}
      {fallbackCandidate && (
        <header className="sticky top-0 z-30 bg-[#FFF8EE]/90 px-4 pb-2.5 pt-3 backdrop-blur-md sm:px-6 dark:bg-[#13172B]/90">
          <div className="mx-auto max-w-6xl">
            <div className="flex items-center gap-3 rounded-[26px] border-2 border-[#EAD8C0] bg-[#FFFFFF] p-2.5 shadow-[0_6px_0_#DFCBB0] sm:gap-4 dark:border-[#343E6E] dark:bg-[#1E2442] dark:shadow-[0_6px_0_#0A0D1C]">
              <button
                type="button"
                onClick={() => handleOpenCollection(fallbackCandidate.collection)}
                className="flex min-w-0 flex-1 items-center gap-3 text-left transition-transform active:scale-[0.99] sm:gap-4"
              >
                <div className="relative aspect-square h-16 w-16 shrink-0 overflow-hidden rounded-2xl border-2 border-[#EAD8C0] bg-[#FFF2DF] sm:h-20 sm:w-20 dark:border-[#434F87] dark:bg-[#14182E]">
                  <CoverArt
                    src={fallbackCandidate.collection.coverUrl}
                    title={fallbackCandidate.collection.title}
                    kind={fallbackCandidate.collection.kind}
                    className="h-full w-full"
                  />
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 text-xs font-extrabold text-[#E85D1A] dark:text-[#FFB84D]">
                    {isHeaderPlaying && <SoundWaveBars />}
                    <span>{headerKicker}</span>
                  </div>
                  <h1 className="font-display mt-0.5 truncate text-lg font-bold tracking-wide text-[#1F2238] sm:text-xl dark:text-[#FFFDF7]">
                    {fallbackCandidate.collection.title}
                  </h1>
                  <p className="font-mono-tabular mt-0.5 truncate text-xs font-semibold text-[#646982] dark:text-[#B4BEE0]">
                    {isHeaderActive
                      ? `${fallbackCandidate.collection.kind === 'audiobook' ? 'Chapter' : 'Track'} ${
                          activeTrackIndex + 1
                        } · ${formatClock(currentTime)}${isHeaderPlaying ? '' : ' paused'}`
                      : fallbackCandidate.bookmark && !fallbackCandidate.bookmark.completed
                        ? `${fallbackCandidate.collection.kind === 'audiobook' ? 'Chapter' : 'Track'} ${
                            fallbackCandidate.bookmark.trackIndex + 1
                          } · ${formatClock(fallbackCandidate.bookmark.positionSec)} saved`
                        : `${fallbackCandidate.collection.author} · ${formatDurationSummary(
                            fallbackCandidate.collection.totalDurationSec,
                          )}`}
                  </p>
                  {hasHeaderResume && (
                    <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[#F2E6D5] dark:bg-[#13172B]">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-[#FF8C3B] to-[#FFB84D]"
                        style={{ width: `${getLivePercent(fallbackCandidate.collection)}%` }}
                      />
                    </div>
                  )}
                </div>
              </button>

              <button
                type="button"
                onClick={() => {
                  if (isHeaderActive) {
                    togglePlay();
                  } else {
                    playCollection(fallbackCandidate.collection);
                  }
                }}
                aria-label={headerButtonLabel}
                className="flex h-14 w-32 shrink-0 items-center justify-center rounded-2xl bg-[#FF8C3B] text-[#1A130B] shadow-[0_5px_0_#C2520B] transition-all active:translate-y-[3px] active:shadow-[0_2px_0_#C2520B] sm:h-16 sm:w-48"
              >
                {isHeaderPlaying ? (
                  <Pause className="h-8 w-8 fill-current" />
                ) : (
                  <Play className="ml-0.5 h-8 w-8 fill-current" />
                )}
              </button>

              <button
                type="button"
                onClick={() => setShowPowerModal(true)}
                aria-label="Turn off StoryBox"
                title="Turn off StoryBox"
                className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border-2 border-[#EAD8C0] bg-[#FAF4EA] text-[#646982] shadow-[0_4px_0_#DFCBB0] transition-all hover:text-[#BE123C] active:translate-y-[2px] active:shadow-[0_2px_0_#DFCBB0] sm:h-14 sm:w-14 dark:border-[#343E6E] dark:bg-[#273058] dark:text-[#B4BEE0] dark:shadow-[0_4px_0_#0A0D1C] dark:hover:text-[#FDA4AF]"
              >
                <Power className="h-5 w-5 sm:h-6 sm:w-6" />
              </button>
            </div>
          </div>
        </header>
      )}

      {/* Main Scrollable Storybook Shelf */}
      <main className="relative z-10 mx-auto w-full max-w-6xl flex-1 px-4 pb-10 pt-4 sm:px-6">
        {loading ? (
          <div className={`grid gap-4 sm:gap-5 ${gridColsClass}`}>
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <div
                key={n}
                className="h-[calc(100dvh-9.5rem)] min-h-[240px] animate-pulse rounded-[26px] border-2 border-[#EAD8C0] bg-[#FFF2DF] dark:border-[#343E6E] dark:bg-[#1E2442]"
              />
            ))}
          </div>
        ) : error ? (
          <div className="mx-auto my-12 max-w-md rounded-[26px] border-2 border-[#EAD8C0] bg-[#FFFFFF] p-6 text-center shadow-[0_6px_0_#DFCBB0] dark:border-[#343E6E] dark:bg-[#1E2442] dark:shadow-[0_6px_0_#0A0D1C]">
            <p className="font-display text-xl font-bold">Could not load your stories</p>
            <p className="mt-1 text-sm text-[#646982] dark:text-[#B4BEE0]">{error}</p>
            <button
              type="button"
              onClick={() => void refreshLibrary(false)}
              className="font-display mt-5 inline-flex h-13 items-center justify-center rounded-2xl bg-[#FF8C3B] px-6 text-base font-bold text-[#1A130B] shadow-[0_5px_0_#C2520B] active:translate-y-[3px] active:shadow-[0_2px_0_#C2520B]"
            >
              Try Again
            </button>
          </div>
        ) : (
          <>
            {collections.length === 0 ? (
              <div className="mx-auto my-12 max-w-md rounded-[26px] border-2 border-[#EAD8C0] bg-[#FFFFFF] p-8 text-center shadow-[0_6px_0_#DFCBB0] dark:border-[#343E6E] dark:bg-[#1E2442] dark:shadow-[0_6px_0_#0A0D1C]">
                <div className="mx-auto mb-3 flex h-16 w-16 items-center justify-center rounded-2xl bg-[#FFF2DF] text-[#E85D1A] dark:bg-[#13172B] dark:text-[#FFB84D]">
                  <BookOpen className="h-8 w-8" />
                </div>
                <h2 className="font-display text-2xl font-bold">Nothing on this shelf yet</h2>
                <p className="mt-1.5 text-sm text-[#646982] dark:text-[#B4BEE0]">
                  Add MP3s or audiobooks from the Parent Portal over Wi-Fi.
                </p>
                <div className="mt-5 flex items-center justify-center gap-3">
                  <button
                    type="button"
                    onClick={() => setShowParentModal(true)}
                    className="font-display inline-flex h-13 items-center justify-center rounded-2xl bg-[#FF8C3B] px-6 text-base font-bold text-[#1A130B] shadow-[0_5px_0_#C2520B] active:translate-y-[3px] active:shadow-[0_2px_0_#C2520B]"
                  >
                    Connect Parent Portal
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowPowerModal(true)}
                    aria-label="Turn off StoryBox"
                    className="inline-flex h-13 w-13 items-center justify-center rounded-2xl border-2 border-[#EAD8C0] bg-[#FAF4EA] text-[#646982] shadow-[0_4px_0_#DFCBB0] dark:border-[#343E6E] dark:bg-[#273058] dark:text-[#B4BEE0] dark:shadow-[0_4px_0_#0A0D1C]"
                  >
                    <Power className="h-5 w-5" />
                  </button>
                </div>
              </div>
            ) : (
              /* Chunky Tactile Storybook Tiles */
              <section aria-label="Story and music shelf" className={`grid gap-4 sm:gap-6 ${gridColsClass}`}>
                {collections.map((col, idx) => {
                  const isCurrent = activeCollection?.id === col.id;
                  const pct = getLivePercent(col);
                  const theme = TILE_THEMES[idx % TILE_THEMES.length];
                  const unitLabel =
                    col.kind === 'audiobook'
                      ? `${col.tracks.length} ${col.tracks.length === 1 ? 'chapter' : 'chapters'}`
                      : `${col.tracks.length} ${col.tracks.length === 1 ? 'song' : 'songs'}`;

                  return (
                    <button
                      key={col.id}
                      type="button"
                      onClick={() => handleOpenCollection(col)}
                      className={`group flex h-[calc(100dvh-9.5rem)] min-h-[240px] flex-col overflow-hidden rounded-[26px] border-2 p-2.5 text-left transition-all active:translate-y-[4px] active:shadow-[0_2px_0_#0B0D1D] ${
                        theme.card
                      } ${
                        isCurrent
                          ? 'ring-2 ring-[#FFB84D]/75 ring-offset-2 ring-offset-[#FFF8EE] dark:ring-offset-[#13172B]'
                          : 'hover:-translate-y-0.5'
                      }`}
                    >
                      <div className="relative min-h-0 w-full flex-1 overflow-hidden rounded-2xl bg-[#F3E7D6] dark:bg-[#13172B]">
                        <CoverArt
                          src={col.coverUrl}
                          title={col.title}
                          kind={col.kind}
                          className="h-full w-full transition-transform duration-300 group-hover:scale-[1.04]"
                        />

                        {pct > 0 && pct < 100 && (
                          <div className="absolute inset-x-0 bottom-0 h-2 bg-black/35">
                            <div
                              className={`h-full ${theme.bar}`}
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        )}
                      </div>

                      <div className="shrink-0 px-1.5 pb-1 pt-2.5">
                        <h3 className="font-display line-clamp-2 text-base font-bold leading-snug tracking-wide text-[#1F2238] sm:text-lg dark:text-[#FFFDF7]">
                          {col.title}
                        </h3>
                        <p className="mt-1 flex items-center gap-1.5 truncate text-xs font-bold text-[#646982] dark:text-[#B4BEE0]">
                          {isCurrent && isPlaying ? (
                            <span className={`inline-flex items-center gap-1.5 ${theme.accent}`}>
                              <SoundWaveBars />
                              <span>Playing now</span>
                            </span>
                          ) : (
                            <span>{unitLabel}</span>
                          )}
                          <span aria-hidden="true">·</span>
                          <span className="font-mono-tabular">{formatDurationSummary(col.totalDurationSec)}</span>
                        </p>
                      </div>
                    </button>
                  );
                })}
              </section>
            )}
          </>
        )}
      </main>

      <ParentConnectModal
        open={showParentModal}
        onClose={() => setShowParentModal(false)}
        onOpenParentPortal={onNavigateParent}
      />

      {showPowerModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="poweroff-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-sm rounded-[26px] border-2 border-[#EAD8C0] bg-[#FFFFFF] p-6 text-center shadow-[0_8px_0_#DFCBB0] dark:border-[#343E6E] dark:bg-[#1E2442] dark:shadow-[0_8px_0_#0A0D1C]">
            <div className="mx-auto mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-rose-500/15 text-rose-500 dark:text-rose-400">
              <Power className="h-7 w-7" />
            </div>
            <h2 id="poweroff-title" className="font-display text-xl font-bold">
              Turn off StoryBox?
            </h2>
            <p className="mt-1.5 text-sm text-[#646982] dark:text-[#B4BEE0]">
              Wait until the green light stops blinking before unplugging.
            </p>
            <div className="mt-5 grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => setShowPowerModal(false)}
                className="font-display h-13 rounded-2xl border-2 border-[#EAD8C0] bg-[#FAF4EA] text-base font-bold text-[#1F2238] shadow-[0_4px_0_#DFCBB0] active:translate-y-[2px] dark:border-[#343E6E] dark:bg-[#273058] dark:text-[#FFFDF7] dark:shadow-[0_4px_0_#0A0D1C]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={poweringOff}
                onClick={() => void handlePowerOff()}
                className="font-display h-13 rounded-2xl bg-[#D94854] text-base font-bold text-white shadow-[0_4px_0_#9E2430] active:translate-y-[2px]"
              >
                {poweringOff ? 'Stopping...' : 'Turn Off'}
              </button>
            </div>
          </div>
        </div>
      )}

      {poweredOff && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#090B17]/95 p-6 text-center text-[#FFFDF7]">
          <div className="max-w-sm rounded-[26px] border-2 border-[#343E6E] bg-[#1E2442] p-6 shadow-[0_8px_0_#0A0D1C]">
            <div className="mx-auto mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-rose-500/15 text-rose-400">
              <Power className="h-7 w-7" />
            </div>
            <h2 className="font-display text-xl font-bold">Turning off StoryBox...</h2>
            <p className="mt-1.5 text-sm text-[#B4BEE0]">
              On Raspberry Pi, wait until the green LED stops blinking before unplugging.
            </p>
            <button
              type="button"
              onClick={() => setPoweredOff(false)}
              className="font-display mt-5 inline-flex h-11 items-center justify-center rounded-xl border border-[#343E6E] bg-[#273058] px-4 text-sm font-bold text-[#FFFDF7]"
            >
              Wake Preview
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
