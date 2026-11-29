import { useState } from 'react';
import { BookOpen, Music } from 'lucide-react';
import type { CollectionKind } from '../types.ts';

interface CoverArtProps {
  src?: string;
  title: string;
  kind: CollectionKind;
  className?: string;
}

const FALLBACK_PALETTES = [
  'from-amber-200 via-orange-100 to-rose-200 dark:from-amber-950 dark:via-slate-800 dark:to-orange-950',
  'from-sky-200 via-indigo-100 to-teal-100 dark:from-slate-800 dark:via-indigo-950 dark:to-sky-950',
  'from-emerald-200 via-teal-100 to-amber-100 dark:from-emerald-950 dark:via-slate-800 dark:to-teal-950',
  'from-rose-200 via-amber-100 to-orange-100 dark:from-rose-950 dark:via-slate-800 dark:to-amber-950',
];

function getPaletteIndex(title: string): number {
  let hash = 0;
  for (let i = 0; i < title.length; i++) {
    hash = (hash * 31 + title.charCodeAt(i)) | 0;
  }
  return Math.abs(hash) % FALLBACK_PALETTES.length;
}

export function CoverArt({ src, title, kind, className = '' }: CoverArtProps) {
  const [failed, setFailed] = useState(false);

  if (!src || failed) {
    const gradient = FALLBACK_PALETTES[getPaletteIndex(title)];
    return (
      <div
        className={`relative flex flex-col items-center justify-center overflow-hidden bg-gradient-to-br ${gradient} p-4 text-center select-none ${className}`}
      >
        <div className="mb-2 flex h-12 w-12 items-center justify-center rounded-2xl bg-white/75 text-[#1E242B] shadow-sm dark:bg-slate-900/75 dark:text-[#F2EFE9]">
          {kind === 'music' ? <Music className="h-6 w-6" /> : <BookOpen className="h-6 w-6" />}
        </div>
        <span className="font-display line-clamp-2 text-sm font-semibold text-[#1E242B] dark:text-[#F2EFE9]">
          {title}
        </span>
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={`${title} cover`}
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className={`object-cover select-none ${className}`}
      loading="lazy"
    />
  );
}
