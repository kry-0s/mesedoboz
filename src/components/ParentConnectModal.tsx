import { useEffect, useState } from 'react';
import { ExternalLink, ShieldCheck, Wifi, X } from 'lucide-react';
import { usePlayer } from '../context/PlayerContext.tsx';

interface ParentConnectModalProps {
  open: boolean;
  onClose: () => void;
  onOpenParentPortal: () => void;
}

export function ParentConnectModal({ open, onClose, onOpenParentPortal }: ParentConnectModalProps) {
  const { settings, hardware, lanUrls } = usePlayer();
  const [qrData, setQrData] = useState<{ url: string; svg: string } | null>(null);

  useEffect(() => {
    if (!open) return;
    let active = true;
    fetch('/api/parent-qr')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data?.svg) {
          setQrData({ url: data.url, svg: data.svg });
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [open]);

  if (!open) return null;

  const displayUrl = qrData?.url || lanUrls[0] || `${window.location.origin}/parent`;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Parent Portal Access"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md rounded-3xl border border-[#E7E2DA] bg-[#FFFFFF] p-6 shadow-2xl dark:border-[#26303E] dark:bg-[#1A222D]"
      >
        <div className="mb-4 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#F06423]/10 text-[#F06423] dark:bg-[#E07A3F]/15 dark:text-[#E07A3F]">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h2 className="font-display text-xl font-bold text-[#1E242B] dark:text-[#F2EFE9]">
                Parent Portal
              </h2>
              <p className="text-sm text-[#5C6672] dark:text-[#9AA5B4]">
                Manage stories &amp; volume over Wi-Fi
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close parent dialog"
            className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#E7E2DA] text-[#5C6672] hover:bg-[#F3EFE9] dark:border-[#26303E] dark:text-[#9AA5B4] dark:hover:bg-[#26303E]"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex flex-col items-center rounded-2xl border border-[#E7E2DA] bg-[#FAF8F5] p-5 text-center dark:border-[#26303E] dark:bg-[#11161D]">
          {qrData?.svg ? (
            <div
              className="mb-3 h-40 w-40 overflow-hidden rounded-xl bg-white p-2 shadow-sm [&>svg]:h-full [&>svg]:w-full"
              // SVG generated locally by qrcode package on Express server
              dangerouslySetInnerHTML={{ __html: qrData.svg }}
            />
          ) : (
            <div className="mb-3 flex h-40 w-40 items-center justify-center rounded-xl border border-[#E7E2DA] bg-white text-xs text-[#5C6672]">
              Generating QR...
            </div>
          )}

          <div className="flex items-center gap-1.5 text-xs font-medium text-[#5C6672] dark:text-[#9AA5B4]">
            <Wifi className="h-3.5 w-3.5" />
            <span>Scan with your phone on home Wi-Fi</span>
          </div>
          <p className="font-mono-tabular mt-1 break-all text-sm font-semibold text-[#1E242B] dark:text-[#F2EFE9]">
            {displayUrl}
          </p>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-[#5C6672] dark:text-[#9AA5B4]">
          <span>Max volume cap: {settings.maxVolumePercent}%</span>
          <span aria-hidden="true">·</span>
          <span>
            {hardware?.wm8960Detected ? `WM8960 HAT (Card ${hardware.cardIndex})` : 'Browser audio output'}
          </span>
        </div>

        <div className="mt-5 flex gap-3">
          <button
            type="button"
            onClick={onClose}
            className="flex h-12 flex-1 items-center justify-center rounded-2xl border border-[#E7E2DA] text-sm font-semibold text-[#1E242B] hover:bg-[#F3EFE9] dark:border-[#26303E] dark:text-[#F2EFE9] dark:hover:bg-[#26303E]"
          >
            Back to Kid View
          </button>
          <button
            type="button"
            onClick={() => {
              onClose();
              onOpenParentPortal();
            }}
            className="flex h-12 flex-1 items-center justify-center gap-2 rounded-2xl bg-[#F06423] px-4 text-sm font-semibold text-white transition-transform active:scale-[0.98] dark:bg-[#E07A3F]"
          >
            <span>Open Here</span>
            <ExternalLink className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
