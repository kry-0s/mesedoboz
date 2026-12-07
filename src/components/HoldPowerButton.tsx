import { useCallback, useEffect, useRef, useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent, PointerEvent as ReactPointerEvent } from 'react';
import { Power } from 'lucide-react';

interface HoldPowerButtonProps {
  onTrigger: () => void;
  disabled?: boolean;
  className?: string;
}

const HOLD_DURATION_MS = 3000;

export function HoldPowerButton({ onTrigger, disabled = false, className = '' }: HoldPowerButtonProps) {
  const [progress, setProgress] = useState(0);
  const [holding, setHolding] = useState(false);
  const [hintText, setHintText] = useState<string | null>(null);

  const btnRef = useRef<HTMLButtonElement | null>(null);
  const rafRef = useRef<number | null>(null);
  const hintTimerRef = useRef<number | null>(null);
  const startTimeRef = useRef<number>(0);
  const triggeredRef = useRef(false);
  const activePointerIdRef = useRef<number | null>(null);
  const keyHeldRef = useRef(false);

  const clearAnim = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
  }, []);

  const flashHint = useCallback(() => {
    if (hintTimerRef.current !== null) {
      window.clearTimeout(hintTimerRef.current);
    }
    setHintText('Hold 3s to turn off');
    hintTimerRef.current = window.setTimeout(() => {
      setHintText(null);
      hintTimerRef.current = null;
    }, 1600);
  }, []);

  const cancelHold = useCallback(
    (showTapHint = false) => {
      const wasHolding = holding || rafRef.current !== null;
      const elapsed = performance.now() - startTimeRef.current;
      clearAnim();
      activePointerIdRef.current = null;
      keyHeldRef.current = false;
      setHolding(false);
      setProgress(0);
      if (showTapHint && wasHolding && !triggeredRef.current && elapsed < HOLD_DURATION_MS) {
        flashHint();
      }
    },
    [clearAnim, flashHint, holding],
  );

  const startHold = useCallback(() => {
    if (disabled || triggeredRef.current) return;
    if (hintTimerRef.current !== null) {
      window.clearTimeout(hintTimerRef.current);
      hintTimerRef.current = null;
      setHintText(null);
    }
    clearAnim();
    startTimeRef.current = performance.now();
    setHolding(true);

    const step = (now: number) => {
      const elapsed = now - startTimeRef.current;
      const nextProgress = Math.min(1, elapsed / HOLD_DURATION_MS);
      setProgress(nextProgress);
      if (nextProgress >= 1) {
        triggeredRef.current = true;
        clearAnim();
        setHolding(false);
        setProgress(0);
        onTrigger();
        return;
      }
      rafRef.current = requestAnimationFrame(step);
    };

    rafRef.current = requestAnimationFrame(step);
  }, [clearAnim, disabled, onTrigger]);

  useEffect(() => {
    if (!disabled) {
      triggeredRef.current = false;
    }
  }, [disabled]);

  useEffect(() => {
    return () => {
      clearAnim();
      if (hintTimerRef.current !== null) {
        window.clearTimeout(hintTimerRef.current);
      }
    };
  }, [clearAnim]);

  const handlePointerDown = (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (disabled || e.button > 0) return;
    activePointerIdRef.current = e.pointerId;
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // ignore if capture is unavailable
    }
    startHold();
  };

  const handlePointerMove = (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (activePointerIdRef.current !== e.pointerId || !btnRef.current) return;
    const rect = btnRef.current.getBoundingClientRect();
    const slop = 14;
    const inside =
      e.clientX >= rect.left - slop &&
      e.clientX <= rect.right + slop &&
      e.clientY >= rect.top - slop &&
      e.clientY <= rect.bottom + slop;
    if (!inside) {
      cancelHold(false);
    }
  };

  const handlePointerUp = (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (activePointerIdRef.current !== e.pointerId) return;
    cancelHold(true);
  };

  const handleKeyDown = (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== ' ' && e.key !== 'Enter') return;
    e.preventDefault();
    if (!keyHeldRef.current) {
      keyHeldRef.current = true;
      startHold();
    }
  };

  const handleKeyUp = (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== ' ' && e.key !== 'Enter') return;
    e.preventDefault();
    if (keyHeldRef.current) {
      cancelHold(true);
    }
  };

  const remainingSec = Math.max(1, Math.ceil((1 - progress) * 3));
  const ringRadius = 19;
  const ringCircumference = 2 * Math.PI * ringRadius;
  const ringOffset = ringCircumference * (1 - progress);

  return (
    <div className={`relative inline-flex shrink-0 items-center justify-center ${className}`}>
      <button
        ref={btnRef}
        type="button"
        disabled={disabled}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={() => cancelHold(false)}
        onKeyDown={handleKeyDown}
        onKeyUp={handleKeyUp}
        onContextMenu={(e) => e.preventDefault()}
        aria-label="Hold 3 seconds to turn off StoryBox"
        title="Hold 3 seconds to turn off"
        className={`relative flex h-11 w-11 touch-none select-none items-center justify-center rounded-2xl border transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#EF4444] sm:h-12 sm:w-12 ${
          holding
            ? 'border-[#EF4444]/85 bg-[#EF4444]/22 text-[#DC2626] dark:border-[#F87171]/85 dark:bg-[#EF4444]/28 dark:text-[#FCA5A5]'
            : 'border-[#EF4444]/35 bg-[#EF4444]/10 text-[#DC2626] hover:border-[#EF4444]/60 hover:bg-[#EF4444]/18 dark:border-[#F87171]/35 dark:bg-[#EF4444]/14 dark:text-[#F87171] dark:hover:border-[#F87171]/60 dark:hover:bg-[#EF4444]/22'
        }`}
      >
        {/* Continuous 3s circular progress ring */}
        <svg
          viewBox="0 0 48 48"
          aria-hidden="true"
          className={`pointer-events-none absolute inset-0 h-full w-full -rotate-90 transition-opacity duration-100 ${
            holding ? 'opacity-100' : 'opacity-0'
          }`}
        >
          <circle
            cx="24"
            cy="24"
            r={ringRadius}
            fill="none"
            stroke="currentColor"
            strokeOpacity="0.22"
            strokeWidth="2.5"
          />
          <circle
            cx="24"
            cy="24"
            r={ringRadius}
            fill="none"
            stroke="#EF4444"
            strokeWidth="2.75"
            strokeLinecap="round"
            strokeDasharray={ringCircumference}
            strokeDashoffset={ringOffset}
          />
        </svg>

        <Power className="relative z-10 h-[19px] w-[19px] sm:h-5 sm:w-5" strokeWidth={1.9} />
      </button>

      {(holding || hintText) && (
        <div
          role="status"
          aria-live="polite"
          className="pointer-events-none absolute right-0 top-full z-40 mt-2 whitespace-nowrap rounded-lg border border-[#EF4444]/40 bg-[#1E2442] px-2.5 py-1 text-[11px] font-semibold text-[#FCA5A5] shadow-md"
        >
          {holding ? `Hold ${remainingSec}s...` : hintText}
        </div>
      )}
    </div>
  );
}
