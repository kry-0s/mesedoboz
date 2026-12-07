import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Eye, EyeOff, Lock, RefreshCw, Wifi, WifiOff, X } from 'lucide-react';
import type { WifiNetwork, WifiStatus } from '../types.ts';

interface WifiModalProps {
  open: boolean;
  initialStatus: WifiStatus | null;
  onClose: () => void;
  onStatusChange: (status: WifiStatus) => void;
}

export function WifiModal({ open, initialStatus, onClose, onStatusChange }: WifiModalProps) {
  const [status, setStatus] = useState<WifiStatus | null>(initialStatus);
  const [networks, setNetworks] = useState<WifiNetwork[]>([]);
  const [available, setAvailable] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; isError: boolean } | null>(null);

  const [selectedNetwork, setSelectedNetwork] = useState<WifiNetwork | null>(null);
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    setStatus(initialStatus);
  }, [initialStatus]);

  const scanNetworks = useCallback(async () => {
    setScanning(true);
    setFeedback(null);
    try {
      const [statusRes, scanRes] = await Promise.all([
        fetch('/api/wifi/status'),
        fetch('/api/wifi/scan', { method: 'POST' }),
      ]);
      if (statusRes.ok) {
        const st = (await statusRes.json()) as WifiStatus;
        setStatus(st);
        onStatusChange(st);
      }
      if (scanRes.ok) {
        const data = (await scanRes.json()) as {
          available: boolean;
          networks: WifiNetwork[];
          error?: string | null;
        };
        setAvailable(Boolean(data.available));
        setNetworks(data.networks || []);
        if (data.error && (!data.networks || data.networks.length === 0)) {
          setFeedback({ text: data.error, isError: false });
        }
      }
    } catch {
      setFeedback({ text: 'Could not reach StoryBox Wi-Fi service.', isError: true });
    } finally {
      setScanning(false);
    }
  }, [onStatusChange]);

  useEffect(() => {
    if (!open) return;
    setSelectedNetwork(null);
    setPassword('');
    setShowPassword(false);
    setFeedback(null);
    void scanNetworks();
  }, [open, scanNetworks]);

  const submitConnect = async (network: WifiNetwork, pw: string) => {
    setConnecting(true);
    setFeedback({ text: `Connecting to ${network.ssid}...`, isError: false });
    try {
      const res = await fetch('/api/wifi/connect', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ssid: network.ssid, password: pw }),
      });
      const data = (await res.json()) as { ok: boolean; message: string; status?: WifiStatus };
      if (data.status) {
        setStatus(data.status);
        onStatusChange(data.status);
      }
      if (data.ok) {
        setSelectedNetwork(null);
        setPassword('');
        setFeedback({
          text: `Connected to ${data.status?.ssid || network.ssid}`,
          isError: false,
        });
        await scanNetworks();
      } else if (data.message === 'PASSWORD_REQUIRED') {
        setSelectedNetwork(network);
        setPassword('');
        setFeedback({ text: 'Enter Wi-Fi password to connect.', isError: true });
      } else {
        setFeedback({ text: data.message || 'Could not connect to Wi-Fi.', isError: true });
      }
    } catch {
      setFeedback({ text: 'Connection request failed.', isError: true });
    } finally {
      setConnecting(false);
    }
  };

  const handleSelectNetwork = (net: WifiNetwork) => {
    if (connecting) return;
    if (!net.security || net.saved) {
      void submitConnect(net, '');
    } else {
      setSelectedNetwork(net);
      setPassword('');
      setShowPassword(false);
      setFeedback(null);
    }
  };

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Wi-Fi Networks"
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[88dvh] w-full max-w-lg flex-col rounded-[26px] border-2 border-[#EAD8C0] bg-[#FFFFFF] p-5 shadow-2xl dark:border-[#343E6E] dark:bg-[#1E2442]"
      >
        {/* Header */}
        <div className="mb-3 flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            {selectedNetwork ? (
              <button
                type="button"
                onClick={() => {
                  setSelectedNetwork(null);
                  setPassword('');
                  setFeedback(null);
                }}
                aria-label="Back to Wi-Fi list"
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-[#EAD8C0] bg-[#FFF8EE] text-[#1F2238] hover:bg-[#F3E7D6] dark:border-[#343E6E] dark:bg-[#13172B] dark:text-[#FFFDF7] dark:hover:bg-[#273058]"
              >
                <ArrowLeft className="h-5 w-5" />
              </button>
            ) : (
              <div
                className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl ${
                  status?.connected
                    ? 'bg-[#10B981]/14 text-[#059669] dark:text-[#34D399]'
                    : 'bg-[#F59E0B]/15 text-[#D97706] dark:text-[#FBBF24]'
                }`}
              >
                {status?.connected ? <Wifi className="h-5 w-5" /> : <WifiOff className="h-5 w-5" />}
              </div>
            )}

            <div className="min-w-0">
              <h2 className="font-display truncate text-xl font-bold text-[#1F2238] dark:text-[#FFFDF7]">
                {selectedNetwork ? `Join ${selectedNetwork.ssid}` : 'Wi-Fi Networks'}
              </h2>
              <p className="truncate text-xs font-semibold text-[#646982] dark:text-[#B4BEE0]">
                {status?.connected && status.ssid
                  ? `Connected to ${status.ssid} · ${status.parentUrl}`
                  : 'Not connected · Choose a Wi-Fi network'}
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {!selectedNetwork && (
              <button
                type="button"
                onClick={() => void scanNetworks()}
                disabled={scanning || connecting}
                className="flex h-11 items-center gap-1.5 rounded-2xl border border-[#EAD8C0] bg-[#FFF8EE] px-3.5 text-xs font-bold text-[#1F2238] hover:bg-[#F3E7D6] disabled:opacity-50 dark:border-[#343E6E] dark:bg-[#13172B] dark:text-[#FFFDF7] dark:hover:bg-[#273058]"
              >
                <RefreshCw className={`h-4 w-4 ${scanning ? 'animate-spin' : ''}`} />
                <span>{scanning ? 'Scanning' : 'Scan'}</span>
              </button>
            )}

            <button
              type="button"
              onClick={onClose}
              aria-label="Close Wi-Fi dialog"
              className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#EAD8C0] text-[#646982] hover:bg-[#F3E7D6] dark:border-[#343E6E] dark:text-[#B4BEE0] dark:hover:bg-[#273058]"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {feedback && (
          <div
            className={`mb-3 rounded-xl border px-3.5 py-2 text-xs font-semibold ${
              feedback.isError
                ? 'border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-300'
                : 'border-[#343E6E]/40 bg-[#FFF8EE] text-[#646982] dark:bg-[#13172B] dark:text-[#B4BEE0]'
            }`}
          >
            {feedback.text}
          </div>
        )}

        {selectedNetwork ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submitConnect(selectedNetwork, password);
            }}
            className="space-y-4"
          >
            <div>
              <label
                htmlFor="wifi-password-input"
                className="mb-1.5 block text-xs font-bold text-[#646982] dark:text-[#B4BEE0]"
              >
                Wi-Fi Password
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="wifi-password-input"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter password..."
                  autoFocus
                  className="font-mono-tabular h-12 min-w-0 flex-1 rounded-2xl border border-[#EAD8C0] bg-[#FFF8EE] px-4 text-sm text-[#1F2238] placeholder:text-[#9CA3AF] focus:border-[#FF8C3B] focus:outline-none dark:border-[#343E6E] dark:bg-[#13172B] dark:text-[#FFFDF7]"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((s) => !s)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border border-[#EAD8C0] bg-[#FFF8EE] text-[#646982] hover:bg-[#F3E7D6] dark:border-[#343E6E] dark:bg-[#13172B] dark:text-[#B4BEE0]"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => {
                  setSelectedNetwork(null);
                  setPassword('');
                  setFeedback(null);
                }}
                disabled={connecting}
                className="flex h-12 flex-1 items-center justify-center rounded-2xl border border-[#EAD8C0] text-sm font-bold text-[#1F2238] hover:bg-[#F3E7D6] dark:border-[#343E6E] dark:text-[#FFFDF7] dark:hover:bg-[#273058]"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={connecting}
                className="font-display flex h-12 flex-1 items-center justify-center rounded-2xl bg-[#FF8C3B] text-sm font-bold text-[#1A130B] shadow-[0_4px_0_#C2520B] active:translate-y-[2px] active:shadow-[0_2px_0_#C2520B] disabled:opacity-60"
              >
                {connecting ? 'Connecting...' : 'Connect'}
              </button>
            </div>
          </form>
        ) : (
          <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-0.5">
            {scanning && networks.length === 0 ? (
              <div className="py-10 text-center text-sm font-semibold text-[#646982] dark:text-[#B4BEE0]">
                Scanning nearby Wi-Fi networks...
              </div>
            ) : !available ? (
              <div className="rounded-2xl border border-[#EAD8C0] bg-[#FFF8EE] p-5 text-center text-sm text-[#646982] dark:border-[#343E6E] dark:bg-[#13172B] dark:text-[#B4BEE0]">
                No Wi-Fi adapter detected on this preview host. On Raspberry Pi, available Wi-Fi networks appear here
                for one-tap switching.
              </div>
            ) : networks.length === 0 ? (
              <div className="py-10 text-center text-sm font-semibold text-[#646982] dark:text-[#B4BEE0]">
                No Wi-Fi networks found. Tap Scan to try again.
              </div>
            ) : (
              networks.map((net) => (
                <button
                  key={net.ssid}
                  type="button"
                  disabled={connecting}
                  onClick={() => handleSelectNetwork(net)}
                  className={`flex min-h-[58px] w-full items-center justify-between gap-3 rounded-2xl border px-3.5 py-2.5 text-left transition-colors ${
                    net.inUse
                      ? 'border-[#34D399]/55 bg-[#10B981]/12 dark:bg-[#10B981]/14'
                      : 'border-[#EAD8C0] bg-[#FFF8EE] hover:bg-[#F3E7D6] dark:border-[#343E6E] dark:bg-[#13172B] dark:hover:bg-[#273058]'
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <div
                      className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                        net.inUse ? 'text-[#059669] dark:text-[#34D399]' : 'text-[#D97706] dark:text-[#FFB84D]'
                      }`}
                    >
                      <Wifi className="h-5 w-5" />
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="font-display truncate text-base font-bold text-[#1F2238] dark:text-[#FFFDF7]">
                          {net.ssid}
                        </span>
                        {net.security && (
                          <Lock className="h-3.5 w-3.5 shrink-0 text-[#646982] dark:text-[#B4BEE0]" />
                        )}
                      </div>
                      <p
                        className={`text-xs font-semibold ${
                          net.inUse ? 'text-[#059669] dark:text-[#34D399]' : 'text-[#646982] dark:text-[#B4BEE0]'
                        }`}
                      >
                        {[
                          net.inUse ? 'Connected' : net.saved ? 'Saved' : null,
                          net.security ? 'Secured' : 'Open',
                          `${net.signal}%`,
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                      </p>
                    </div>
                  </div>

                  <span
                    className={`shrink-0 text-xs font-extrabold ${
                      net.inUse ? 'text-[#059669] dark:text-[#34D399]' : 'text-[#E85D1A] dark:text-[#FF8C3B]'
                    }`}
                  >
                    {net.inUse ? 'Connected' : net.saved ? 'Reconnect' : 'Connect'}
                  </span>
                </button>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
