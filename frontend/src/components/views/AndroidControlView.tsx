import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Smartphone,
  Wifi,
  Usb,
  RefreshCw,
  BatteryCharging,
  Battery,
  ShieldAlert,
  AlertCircle,
  Volume2,
  Volume1,
  Power,
  Home,
  ChevronLeft,
  Square,
  Send,
  Link2,
  Upload,
  Play,
} from 'lucide-react';
import { api } from '../../services/api';
import type {
  AndroidScreenshotResponse,
  AndroidStatusResponse,
  AndroidTelemetryResponse,
} from '../../services/api/android';

const QUICK_APPS = [
  { id: 'youtube', label: 'YouTube' },
  { id: 'whatsapp', label: 'WhatsApp' },
  { id: 'chrome', label: 'Chrome' },
  { id: 'camera', label: 'Camera' },
  { id: 'settings', label: 'Settings' },
  { id: 'maps', label: 'Maps' },
  { id: 'spotify', label: 'Spotify' },
  { id: 'gmail', label: 'Gmail' },
];

function formatErr(err: unknown, fallback: string): string {
  const e = err as { code?: string; response?: { data?: { detail?: string } }; message?: string };
  const detail = e?.response?.data?.detail || e?.message || fallback;
  if (e?.code === 'ECONNABORTED' || /timeout/i.test(String(detail))) {
    return 'Request timed out — check backend server and phone USB/Wi-Fi connection.';
  }
  return String(detail);
}

export const AndroidControlView: React.FC = () => {
  const [status, setStatus] = useState<AndroidStatusResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState<boolean>(true);
  const [selectedSerial, setSelectedSerial] = useState<string>('');
  const [telemetry, setTelemetry] = useState<AndroidTelemetryResponse | null>(null);
  const [screen, setScreen] = useState<AndroidScreenshotResponse | null>(null);
  const [autoLive, setAutoLive] = useState<boolean>(false);

  const [wifiHost, setWifiHost] = useState<string>('');
  const [wifiPort, setWifiPort] = useState<string>('5555');
  const [customApp, setCustomApp] = useState<string>('');
  const [textInput, setTextInput] = useState<string>('');
  const [pressEnter, setPressEnter] = useState<boolean>(false);
  const [urlInput, setUrlInput] = useState<string>('');
  const [pushPath, setPushPath] = useState<string>('');

  const [busy, setBusy] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);

  const isMountedRef = useRef<boolean>(true);
  const liveTimerRef = useRef<number | null>(null);
  const inFlightRef = useRef<boolean>(false);

  const fetchStatus = useCallback(async () => {
    setStatusLoading(true);
    try {
      const info = await api.getAndroidStatus();
      if (!isMountedRef.current) return;
      setStatus(info);
      setStatusLoading(false);
      const online = info.devices.filter((d) => d.state === 'device');
      if (online.length > 0 && !selectedSerial) {
        setSelectedSerial(online[0].serial);
      }
    } catch {
      if (isMountedRef.current) setStatusLoading(false);
    }
  }, [selectedSerial]);

  useEffect(() => {
    isMountedRef.current = true;
    void fetchStatus();
    return () => {
      isMountedRef.current = false;
      if (liveTimerRef.current !== null) {
        window.clearTimeout(liveTimerRef.current);
        liveTimerRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const refreshScreen = useCallback(
    async (silent = false) => {
      if (inFlightRef.current) return;
      inFlightRef.current = true;
      try {
        const shot = await api.getAndroidScreenshot(selectedSerial || undefined);
        if (isMountedRef.current) {
          setScreen(shot);
          if (!silent) setErrorMsg(null);
        }
      } catch (err: unknown) {
        if (isMountedRef.current && !silent) {
          setErrorMsg(formatErr(err, 'Could not capture phone screen.'));
        }
      } finally {
        inFlightRef.current = false;
      }
    },
    [selectedSerial]
  );

  const refreshTelemetry = useCallback(async () => {
    try {
      const tel = await api.getAndroidTelemetry(selectedSerial || undefined);
      if (isMountedRef.current) setTelemetry(tel);
    } catch (err: unknown) {
      if (isMountedRef.current) setErrorMsg(formatErr(err, 'Could not read phone telemetry.'));
    }
  }, [selectedSerial]);

  useEffect(() => {
    if (!autoLive) {
      if (liveTimerRef.current !== null) {
        window.clearTimeout(liveTimerRef.current);
        liveTimerRef.current = null;
      }
      return;
    }
    let cancelled = false;
    const tick = async () => {
      if (cancelled || !isMountedRef.current) return;
      await refreshScreen(true);
      if (!cancelled && isMountedRef.current) {
        liveTimerRef.current = window.setTimeout(() => void tick(), 1500);
      }
    };
    void tick();
    return () => {
      cancelled = true;
      if (liveTimerRef.current !== null) {
        window.clearTimeout(liveTimerRef.current);
        liveTimerRef.current = null;
      }
    };
  }, [autoLive, refreshScreen]);

  const handleEnablePermission = async () => {
    setErrorMsg(null);
    try {
      await api.setPermissionMode('device_control', 'allow');
      setInfoMsg('Device Control permission enabled.');
      await fetchStatus();
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Failed to enable Device Control permission.'));
    }
  };

  const handleConnectWifi = async () => {
    if (!wifiHost.trim()) return;
    setBusy(true);
    setErrorMsg(null);
    setInfoMsg(null);
    try {
      const res = await api.connectAndroidWifi(wifiHost.trim(), parseInt(wifiPort, 10) || 5555);
      if (res.success) setInfoMsg(res.message);
      else setErrorMsg(res.message);
      await fetchStatus();
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Wi-Fi ADB connection failed.'));
    } finally {
      if (isMountedRef.current) setBusy(false);
    }
  };

  const handleEnableTcpip = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.enableAndroidTcpip(selectedSerial || undefined, 5555);
      if (res.phone_ip) setWifiHost(res.phone_ip);
      setInfoMsg(
        res.phone_ip
          ? `Wi-Fi ADB enabled on port 5555! Detected phone IP: ${res.phone_ip}`
          : res.message
      );
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Could not enable TCP/IP mode.'));
    } finally {
      if (isMountedRef.current) setBusy(false);
    }
  };

  const handleScreenClick = async (e: React.MouseEvent<HTMLImageElement>) => {
    if (!screen) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const relX = (e.clientX - rect.left) / rect.width;
    const relY = (e.clientY - rect.top) / rect.height;
    const tapX = Math.max(0, Math.round(relX * screen.original_width));
    const tapY = Math.max(0, Math.round(relY * screen.original_height));
    try {
      await api.tapAndroid(tapX, tapY, selectedSerial || undefined);
      window.setTimeout(() => void refreshScreen(true), 350);
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Tap failed.'));
    }
  };

  const handleKey = async (key: string) => {
    try {
      await api.sendAndroidKey(key, selectedSerial || undefined);
      window.setTimeout(() => void refreshScreen(true), 300);
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, `Key '${key}' failed.`));
    }
  };

  const handleLaunchApp = async (app: string) => {
    if (!app.trim()) return;
    setErrorMsg(null);
    try {
      const res = await api.launchAndroidApp(app.trim(), selectedSerial || undefined);
      setInfoMsg(`Launched ${res.package}`);
      window.setTimeout(() => void refreshScreen(true), 600);
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, `Could not launch '${app}'.`));
    }
  };

  const handleSendText = async () => {
    if (!textInput) return;
    try {
      await api.sendAndroidText(textInput, pressEnter, selectedSerial || undefined);
      setTextInput('');
      window.setTimeout(() => void refreshScreen(true), 350);
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Failed to send text.'));
    }
  };

  const handleOpenUrl = async () => {
    if (!urlInput.trim()) return;
    try {
      await api.openAndroidUrl(urlInput.trim(), selectedSerial || undefined);
      setInfoMsg(`Opened ${urlInput.trim()} on phone.`);
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Failed to open URL on phone.'));
    }
  };

  const handlePushFile = async () => {
    if (!pushPath.trim()) return;
    setBusy(true);
    try {
      const res = await api.pushAndroidFile(pushPath.trim(), selectedSerial || undefined);
      setInfoMsg(`Pushed ${res.filename} to /sdcard/Download/`);
      setPushPath('');
    } catch (err: unknown) {
      setErrorMsg(formatErr(err, 'Failed to push file to phone.'));
    } finally {
      if (isMountedRef.current) setBusy(false);
    }
  };

  const permBlocked = status !== null && !status.device_permission.granted;
  const onlineDevices = status?.devices.filter((d) => d.state === 'device') || [];

  return (
    <div className="space-y-4">
      {/* Header Banner */}
      <div className="glass-panel p-4 border border-cyan-500/25 bg-slate-950/70 rounded-2xl flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-cyan-500/15 border border-cyan-400/40 flex items-center justify-center shadow-[0_0_20px_rgba(34,211,238,0.2)]">
            <Smartphone className="w-5 h-5 text-cyan-300" />
          </div>
          <div>
            <h2 className="font-display text-lg font-bold tracking-wider text-white">
              Android <span className="text-cyan-400">ADB Control</span>
            </h2>
            <p className="text-xs text-slate-400 font-mono">
              USB &amp; Wi-Fi ADB · Click-to-Tap Screen Mirror · Telemetry · App Launcher · File Push
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono">
          {!status && !statusLoading ? (
            <>
              <span className="px-2.5 py-1 rounded-full border bg-amber-950/60 border-amber-500/40 text-amber-300">
                BACKEND: UNREACHABLE
              </span>
              <button
                type="button"
                onClick={() => void fetchStatus()}
                className="px-2.5 py-1 rounded-full border bg-slate-900 border-cyan-500/40 text-cyan-300 flex items-center gap-1 cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" /> Retry
              </button>
            </>
          ) : (
            <>
              <span
                className={`px-2 py-1 rounded-full border ${
                  !status
                    ? 'bg-slate-900 border-slate-700 text-slate-400'
                    : status.adb_installed
                      ? 'bg-emerald-950/50 border-emerald-500/40 text-emerald-300'
                      : 'bg-rose-950/50 border-rose-500/40 text-rose-300'
                }`}
              >
                ADB: {!status ? '...' : status.adb_installed ? 'READY' : 'MISSING'}
              </span>
              <span
                className={`px-2 py-1 rounded-full border ${
                  onlineDevices.length > 0
                    ? 'bg-cyan-950/60 border-cyan-400/50 text-cyan-200'
                    : 'bg-slate-900 border-slate-700 text-slate-400'
                }`}
              >
                DEVICES: {!status ? '...' : onlineDevices.length}
              </span>
              <span
                className={`px-2 py-1 rounded-full border ${
                  !status
                    ? 'bg-slate-900 border-slate-700 text-slate-400'
                    : status.device_permission.granted
                      ? 'bg-emerald-950/50 border-emerald-500/40 text-emerald-300'
                      : 'bg-rose-950/50 border-rose-500/40 text-rose-300'
                }`}
              >
                PERM: {!status ? '...' : status.device_permission.granted ? 'ALLOWED' : 'BLOCKED'}
              </span>
            </>
          )}
        </div>
      </div>

      {permBlocked && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-950/40 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-xs text-amber-200">
            <ShieldAlert className="w-4 h-4 shrink-0 text-amber-400" />
            <span>
              <strong>Device Control</strong> permission is currently blocked in Settings →
              Permissions. Enable it to control connected Android phones.
            </span>
          </div>
          <button
            type="button"
            onClick={() => void handleEnablePermission()}
            className="px-3.5 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/60 text-amber-100 text-xs font-semibold cursor-pointer"
          >
            Enable Device Control
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-2.5 text-xs text-rose-200 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
          <span>{errorMsg}</span>
        </div>
      )}
      {infoMsg && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-200">
          {infoMsg}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Left: Interactive Phone Screen Mirror */}
        <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 flex flex-col items-center gap-3">
          <div className="w-full flex items-center justify-between text-xs">
            <span className="font-tech font-bold uppercase tracking-wider text-cyan-300">
              Live Phone Mirror
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => void refreshScreen(false)}
                className="px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-cyan-300 flex items-center gap-1 cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" /> Snap
              </button>
              <button
                type="button"
                onClick={() => setAutoLive((v) => !v)}
                className={`px-2 py-1 rounded-lg border text-[11px] cursor-pointer ${
                  autoLive
                    ? 'bg-emerald-500/20 border-emerald-400 text-emerald-200'
                    : 'bg-slate-900 border-slate-700 text-slate-300'
                }`}
              >
                {autoLive ? 'Live ON' : 'Auto-Live'}
              </button>
            </div>
          </div>

          <div className="w-[260px] h-[520px] rounded-[28px] border-4 border-slate-800 bg-[#04070d] overflow-hidden flex items-center justify-center shadow-[0_0_25px_rgba(6,182,212,0.12)]">
            {screen ? (
              <img
                src={`data:${screen.mime};base64,${screen.image_base64}`}
                alt="Android phone screen"
                onClick={(e) => void handleScreenClick(e)}
                className="w-full h-full object-contain cursor-crosshair select-none"
                title="Click anywhere to tap on your phone"
              />
            ) : (
              <div className="text-center p-5 space-y-2">
                <Smartphone className="w-10 h-10 mx-auto text-cyan-500/40" />
                <p className="text-[11px] text-slate-400">
                  Connect your Android phone via USB or Wi-Fi ADB, then click{' '}
                  <strong className="text-cyan-300">Snap</strong>.
                </p>
              </div>
            )}
          </div>

          {/* Hardware Nav Buttons */}
          <div className="grid grid-cols-6 gap-1.5 w-full">
            {[
              { key: 'back', icon: ChevronLeft, label: 'Back' },
              { key: 'home', icon: Home, label: 'Home' },
              { key: 'recents', icon: Square, label: 'Recents' },
              { key: 'volume_down', icon: Volume1, label: 'Vol-' },
              { key: 'volume_up', icon: Volume2, label: 'Vol+' },
              { key: 'power', icon: Power, label: 'Power' },
            ].map((b) => {
              const Icon = b.icon;
              return (
                <button
                  key={b.key}
                  type="button"
                  onClick={() => void handleKey(b.key)}
                  title={b.label}
                  className="py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 flex items-center justify-center cursor-pointer"
                >
                  <Icon className="w-4 h-4" />
                </button>
              );
            })}
          </div>
        </div>

        {/* Right 2 Columns: Connection, Telemetry, Quick Apps & Actions */}
        <div className="lg:col-span-2 space-y-4">
          {/* Connection Panel */}
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1.5">
                <Usb className="w-3.5 h-3.5" /> Connection (USB &amp; Wi-Fi ADB)
              </h3>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    void fetchStatus();
                    void refreshTelemetry();
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-cyan-300 flex items-center gap-1 cursor-pointer"
                >
                  <RefreshCw className="w-3 h-3" /> Scan
                </button>
                <button
                  type="button"
                  disabled={busy || onlineDevices.length === 0}
                  onClick={() => void handleEnableTcpip()}
                  className="px-2.5 py-1 rounded-lg bg-cyan-500/15 border border-cyan-500/40 text-[11px] text-cyan-200 disabled:opacity-40 cursor-pointer"
                >
                  USB → Wi-Fi (5555)
                </button>
              </div>
            </div>

            {status && status.devices.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {status.devices.map((d) => (
                  <button
                    key={d.serial}
                    type="button"
                    onClick={() => setSelectedSerial(d.serial)}
                    className={`px-3 py-1.5 rounded-lg border text-xs font-mono flex items-center gap-1.5 cursor-pointer ${
                      selectedSerial === d.serial
                        ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                        : 'bg-slate-900 border-slate-700 text-slate-300'
                    }`}
                  >
                    {d.is_wifi ? <Wifi className="w-3 h-3" /> : <Usb className="w-3 h-3" />}
                    {d.model || d.serial}
                    <span
                      className={`text-[10px] ${
                        d.state === 'device' ? 'text-emerald-400' : 'text-amber-400'
                      }`}
                    >
                      ({d.state})
                    </span>
                  </button>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-400 bg-slate-900/70 border border-slate-800 rounded-xl p-3">
                <strong>Quick Setup:</strong> On your Android phone open{' '}
                <em>Settings → About Phone</em> (tap Build Number 7×) →{' '}
                <em>Developer Options → USB Debugging ON</em> → plug in via USB &amp; tap{' '}
                <em>Allow</em>. (Local ADB detected:{' '}
                <span className="font-mono text-cyan-300">
                  {status?.adb_version || 'checking...'}
                </span>
                )
              </p>
            )}

            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                value={wifiHost}
                onChange={(e) => setWifiHost(e.target.value)}
                placeholder="Phone Wi-Fi IP (e.g. 192.168.1.45)"
                className="flex-1 min-w-[180px] bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 outline-none"
              />
              <input
                type="text"
                value={wifiPort}
                onChange={(e) => setWifiPort(e.target.value)}
                className="w-20 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-100 outline-none"
              />
              <button
                type="button"
                disabled={busy || !wifiHost.trim()}
                onClick={() => void handleConnectWifi()}
                className="px-3.5 py-1.5 rounded-lg bg-cyan-500/20 border border-cyan-400/50 text-xs font-semibold text-cyan-200 flex items-center gap-1 cursor-pointer disabled:opacity-40"
              >
                <Wifi className="w-3.5 h-3.5" /> Connect
              </button>
            </div>
          </div>

          {/* Telemetry */}
          {telemetry && (
            <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div>
                <p className="text-[10px] font-mono text-slate-400">MODEL</p>
                <p className="font-semibold text-white truncate">{telemetry.model || 'Android'}</p>
                <p className="text-[10px] font-mono text-slate-400">
                  Android {telemetry.android_version || '?'}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-mono text-slate-400">BATTERY</p>
                <p className="font-semibold text-emerald-300 flex items-center gap-1">
                  {telemetry.battery.is_charging ? (
                    <BatteryCharging className="w-4 h-4" />
                  ) : (
                    <Battery className="w-4 h-4" />
                  )}
                  {telemetry.battery.level ?? '--'}%
                </p>
                <p className="text-[10px] font-mono text-slate-400">
                  {telemetry.battery.temperature_c != null
                    ? `${telemetry.battery.temperature_c}°C`
                    : telemetry.battery.status}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-mono text-slate-400">SCREEN</p>
                <p className="font-mono text-cyan-300">
                  {telemetry.screen_width}×{telemetry.screen_height}
                </p>
              </div>
              <div className="min-w-0">
                <p className="text-[10px] font-mono text-slate-400">FOREGROUND</p>
                <p className="font-mono text-[11px] text-slate-200 truncate">
                  {telemetry.foreground_app || '—'}
                </p>
              </div>
            </div>
          )}

          {/* Quick Apps */}
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
            <h3 className="text-xs font-tech font-bold uppercase tracking-wider text-cyan-300">
              Quick App Launcher
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {QUICK_APPS.map((a) => (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => void handleLaunchApp(a.id)}
                  className="py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 flex items-center justify-center gap-1.5 cursor-pointer"
                >
                  <Play className="w-3 h-3 text-cyan-400" />
                  {a.label}
                </button>
              ))}
            </div>
            <div className="flex gap-2">
              <input
                type="text"
                value={customApp}
                onChange={(e) => setCustomApp(e.target.value)}
                placeholder="Custom app alias or package (e.g. org.telegram.messenger)"
                className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 outline-none"
              />
              <button
                type="button"
                disabled={!customApp.trim()}
                onClick={() => void handleLaunchApp(customApp)}
                className="px-3.5 py-1.5 rounded-lg bg-cyan-500/20 border border-cyan-400/50 text-xs text-cyan-200 cursor-pointer disabled:opacity-40"
              >
                Launch
              </button>
            </div>
          </div>

          {/* Text, URL & File Push */}
          <div className="glass-panel rounded-2xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
            <div className="flex gap-2 items-center">
              <input
                type="text"
                value={textInput}
                onChange={(e) => setTextInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void handleSendText();
                }}
                placeholder="Type text directly onto phone..."
                className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 outline-none"
              />
              <label className="text-[11px] text-slate-400 flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={pressEnter}
                  onChange={(e) => setPressEnter(e.target.checked)}
                  className="accent-cyan-400"
                />
                Enter
              </label>
              <button
                type="button"
                onClick={() => void handleSendText()}
                className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-cyan-300 flex items-center gap-1 cursor-pointer"
              >
                <Send className="w-3.5 h-3.5" /> Send
              </button>
            </div>

            <div className="flex gap-2">
              <input
                type="text"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="Open URL on phone (https://...)"
                className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 outline-none"
              />
              <button
                type="button"
                onClick={() => void handleOpenUrl()}
                className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-cyan-300 flex items-center gap-1 cursor-pointer"
              >
                <Link2 className="w-3.5 h-3.5" /> Open
              </button>
            </div>

            <div className="flex gap-2">
              <input
                type="text"
                value={pushPath}
                onChange={(e) => setPushPath(e.target.value)}
                placeholder="Push local file path to /sdcard/Download/"
                className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-slate-100 outline-none"
              />
              <button
                type="button"
                disabled={busy || !pushPath.trim()}
                onClick={() => void handlePushFile()}
                className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-cyan-300 flex items-center gap-1 cursor-pointer disabled:opacity-40"
              >
                <Upload className="w-3.5 h-3.5" /> Push
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
