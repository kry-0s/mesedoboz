import { Wifi, WifiOff } from 'lucide-react';

interface WifiStatusButtonProps {
  connected: boolean;
  ssid: string | null;
  onClick: () => void;
  className?: string;
}

export function WifiStatusButton({ connected, ssid, onClick, className = '' }: WifiStatusButtonProps) {
  const label = connected
    ? `Wi-Fi connected (${ssid || 'active'}). Click to switch or inspect.`
    : 'Wi-Fi disconnected. Click to choose a Wi-Fi network.';

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className={`relative flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 sm:h-12 sm:w-12 ${
        connected
          ? 'border-[#10B981]/35 bg-[#10B981]/12 text-[#059669] hover:border-[#10B981]/60 hover:bg-[#10B981]/20 focus-visible:ring-[#10B981] dark:border-[#34D399]/38 dark:bg-[#10B981]/14 dark:text-[#34D399] dark:hover:border-[#34D399]/65 dark:hover:bg-[#10B981]/22'
          : 'border-[#F59E0B]/45 bg-[#F59E0B]/14 text-[#D97706] hover:border-[#F59E0B]/70 hover:bg-[#F59E0B]/22 focus-visible:ring-[#F59E0B] dark:border-[#FBBF24]/45 dark:bg-[#F59E0B]/16 dark:text-[#FBBF24] dark:hover:border-[#FBBF24]/70 dark:hover:bg-[#F59E0B]/24'
      } ${className}`}
    >
      {connected ? (
        <Wifi className="h-[19px] w-[19px] sm:h-5 sm:w-5" strokeWidth={2} />
      ) : (
        <WifiOff className="h-[19px] w-[19px] sm:h-5 sm:w-5" strokeWidth={2} />
      )}
    </button>
  );
}
