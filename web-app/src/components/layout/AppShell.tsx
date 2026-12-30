import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  BarChart3,
  Bell,
  BrainCircuit,
  Calculator,
  CandlestickChart,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Crown,
  FlaskConical,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Radio,
  RefreshCw,
  Search,
  Server,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Layers,
  X,
  Lock,
} from 'lucide-react';
import type { DashboardData, NavRoute, UserProfile } from '../../types/api';

export type NavSectionId = 'WORKSTATION' | 'INTELLIGENCE' | 'RISK & CAPITAL' | 'OPERATIONS' | 'SYSTEM';

export interface NavItemConfig {
  key: string;
  route: NavRoute;
  section: NavSectionId;
  label: string;
  shortLabel: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: string;
  settingsTab?: 'general' | 'security';
}

export const NAV_ITEMS: NavItemConfig[] = [
  // WORKSTATION
  { key: 'dashboard', route: 'dashboard', section: 'WORKSTATION', label: 'Dashboard', shortLabel: 'Home', icon: LayoutDashboard },
  { key: 'trading', route: 'trading', section: 'WORKSTATION', label: 'Trading', shortLabel: 'Trade', icon: CandlestickChart },
  { key: 'trading-mode', route: 'trading-mode', section: 'WORKSTATION', label: 'Trading Mode', shortLabel: 'Mode', icon: SlidersHorizontal },
  { key: 'history', route: 'history', section: 'WORKSTATION', label: 'Trade History', shortLabel: 'History', icon: History },

  // INTELLIGENCE
  { key: 'ai-center', route: 'ai-center', section: 'INTELLIGENCE', label: 'AI Center', shortLabel: 'AI', icon: BrainCircuit, badge: 'AI' },
  { key: 'strategies', route: 'strategies', section: 'INTELLIGENCE', label: 'Strategies', shortLabel: 'Strategy', icon: Layers },
  { key: 'backtesting', route: 'backtesting', section: 'INTELLIGENCE', label: 'Backtesting', shortLabel: 'Backtest', icon: FlaskConical },

  // RISK & CAPITAL
  { key: 'risk', route: 'risk', section: 'RISK & CAPITAL', label: 'Risk Management', shortLabel: 'Risk', icon: ShieldCheck },
  { key: 'lot', route: 'lot', section: 'RISK & CAPITAL', label: 'Lot Management', shortLabel: 'Lot', icon: Calculator },

  // OPERATIONS
  { key: 'vps-monitor', route: 'vps-monitor', section: 'OPERATIONS', label: 'VPS / MT5 Monitor', shortLabel: 'VPS', icon: Server },
  { key: 'reports', route: 'reports', section: 'OPERATIONS', label: 'Reports & Analytics', shortLabel: 'Reports', icon: BarChart3 },
  { key: 'notifications', route: 'notifications', section: 'OPERATIONS', label: 'Notifications', shortLabel: 'Alerts', icon: Bell },

  // SYSTEM
  { key: 'settings', route: 'settings', section: 'SYSTEM', label: 'Settings', shortLabel: 'Settings', icon: Settings, settingsTab: 'general' },
  { key: 'security-devices', route: 'settings', section: 'SYSTEM', label: 'Security & Devices', shortLabel: 'Security', icon: Lock, settingsTab: 'security' },
];

const NAV_SECTIONS: NavSectionId[] = [
  'WORKSTATION',
  'INTELLIGENCE',
  'RISK & CAPITAL',
  'OPERATIONS',
  'SYSTEM',
];

const MOBILE_BOTTOM_KEYS = ['dashboard', 'trading', 'ai-center', 'reports'] as const;

interface AppShellProps {
  currentRoute: NavRoute;
  activeNavKey?: string;
  onNavigate: (route: NavRoute, opts?: { settingsTab?: 'general' | 'security'; navKey?: string }) => void;
  user: UserProfile;
  dashboard: DashboardData | null;
  lastBid?: number | null;
  lastAsk?: number | null;
  lastSyncedAt?: Date | null;
  unreadNotifications: number;
  wsConnected: boolean;
  isRefreshing: boolean;
  onRefresh: () => void;
  onLogout: () => void;
  children: React.ReactNode;
}

const fmtQuote = (v: number | null | undefined) =>
  v == null ? '—' : v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const AppShell: React.FC<AppShellProps> = ({
  currentRoute,
  activeNavKey,
  onNavigate,
  user,
  dashboard,
  lastBid,
  lastAsk,
  lastSyncedAt,
  unreadNotifications,
  wsConnected,
  isRefreshing,
  onRefresh,
  onLogout,
  children,
}) => {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1024 && window.innerWidth < 1280 : false
  );
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [clockText, setClockText] = useState('');

  useEffect(() => {
    const updateClock = () => {
      const now = new Date();
      const dateStr = now.toLocaleDateString('id-ID', {
        weekday: 'short',
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      });
      const timeStr = now.toLocaleTimeString('id-ID', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
      setClockText(`${dateStr} • ${timeStr}`);
    };
    updateClock();
    const id = window.setInterval(updateClock, 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if (e.key === 'Escape') {
        setPaletteOpen(false);
        setMobileDrawerOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const hour = new Date().getHours();
  const greeting =
    hour < 11 ? 'Selamat Pagi,' : hour < 15 ? 'Selamat Siang,' : hour < 19 ? 'Selamat Sore,' : 'Selamat Malam,';

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return NAV_ITEMS;
    return NAV_ITEMS.filter(
      (n) => n.label.toLowerCase().includes(q) || n.section.toLowerCase().includes(q)
    );
  }, [searchQuery]);

  const resolvedNavKey = activeNavKey || currentRoute;

  const handleSelectNav = (item: NavItemConfig) => {
    onNavigate(item.route, { settingsTab: item.settingsTab, navKey: item.key });
    setMobileDrawerOpen(false);
    setPaletteOpen(false);
    setSearchQuery('');
  };

  const eaOnline = dashboard?.vps_ea_status === 'ONLINE';
  const aiOff = dashboard?.ai?.enabled === false;
  const aiModeLabel = aiOff
    ? 'AI OFF'
    : dashboard?.ai?.operating_mode === 'DUAL_AI'
      ? 'Dual-AI'
      : dashboard?.ai?.operating_mode === 'HYBRID'
        ? 'Hybrid AI'
        : dashboard?.full_ai_mode?.enabled
          ? 'Full AI'
          : 'Standard';
  const liveBid = lastBid ?? dashboard?.account_metrics?.current_bid ?? null;
  const liveAsk = lastAsk ?? dashboard?.account_metrics?.current_ask ?? null;
  const liveSpread = dashboard?.account_metrics?.current_spread_points ?? null;
  const syncAgeSec = lastSyncedAt ? Math.max(0, Math.floor((Date.now() - lastSyncedAt.getTime()) / 1000)) : null;

  const renderSidebarContent = (collapsed: boolean) => (
    <div className="flex h-full flex-col justify-between bg-[#0A111E] border-r border-[rgba(148,176,212,0.12)]">
      <div className="flex flex-col min-h-0 flex-1">
        {/* Brand Header — STRICTLY PRESERVES ORIGINAL DBS TRADE LOGO */}
        <div className="flex items-center justify-between gap-2 px-3.5 py-3.5 border-b border-[rgba(148,176,212,0.1)]">
          <button
            type="button"
            onClick={() => handleSelectNav(NAV_ITEMS[0])}
            className="flex items-center gap-2.5 min-w-0 text-left cursor-pointer"
          >
            <div className="h-9 w-9 shrink-0 rounded-xl border border-[#D8B268]/40 bg-[#0F192B] p-1 shadow-sm">
              <img
                src="/brand/dbs-trade-logo.png"
                alt="DBS TRADE"
                className="h-full w-full object-contain"
              />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="font-display text-sm font-extrabold tracking-wider text-[#EEF3F9] truncate">
                    DBS TRADE
                  </span>
                  <span className="rounded-full border border-[#D8B268]/45 bg-[#D8B268]/14 px-1.5 py-0.2 font-mono-num text-[9px] font-bold text-[#F0C985]">
                    v2.2.4
                  </span>
                </div>
                <p className="text-[10px] text-[#64768E] truncate">Institutional Control PRO</p>
              </div>
            )}
          </button>

          <button
            type="button"
            onClick={() => setSidebarCollapsed((c) => !c)}
            aria-label={collapsed ? 'Perluas sidebar' : 'Ciutkan sidebar'}
            className="hidden lg:flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[rgba(148,176,212,0.14)] bg-[#0F192B] text-[#92A4BC] hover:text-[#F0C985] hover:border-[#D8B268]/40 transition cursor-pointer"
          >
            {collapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronLeft className="h-3.5 w-3.5" />}
          </button>
        </div>

        {/* Grouped 5-Category Institutional Navigation */}
        <nav aria-label="Navigasi Utama" className="flex-1 overflow-y-auto px-2 py-2.5 space-y-3">
          {NAV_SECTIONS.map((section) => {
            const sectionItems = NAV_ITEMS.filter((i) => i.section === section);
            return (
              <div key={section} className="space-y-0.5">
                {!collapsed ? (
                  <p className="px-2.5 pb-1 text-[10px] font-bold tracking-[0.14em] text-[#64768E]">
                    {section}
                  </p>
                ) : (
                  <div className="mx-2 my-1.5 h-px bg-[rgba(148,176,212,0.1)]" />
                )}
                {sectionItems.map((item) => {
                  const Icon = item.icon;
                  const active = resolvedNavKey === item.key;
                  const showUnread = item.key === 'notifications' && unreadNotifications > 0;
                  return (
                    <button
                      key={item.key}
                      type="button"
                      onClick={() => handleSelectNav(item)}
                      title={collapsed ? item.label : undefined}
                      className={`group relative flex w-full items-center ${
                        collapsed ? 'justify-center px-2' : 'justify-between px-2.5'
                      } rounded-xl py-2 text-left text-[12.5px] font-medium transition cursor-pointer ${
                        active
                          ? 'bg-gradient-to-r from-[#D8B268]/22 via-[#1A2B45] to-[#142238]/75 text-[#EEF3F9] border border-[#D8B268]/45 shadow-sm'
                          : 'text-[#92A4BC] hover:bg-[#0F192B] hover:text-[#EEF3F9] border border-transparent'
                      }`}
                    >
                      <div className={`flex items-center ${collapsed ? '' : 'gap-2.5'} min-w-0`}>
                        <Icon
                          className={`h-4 w-4 shrink-0 ${
                            active ? 'text-[#F0C985]' : 'text-[#92A4BC] group-hover:text-[#1ED3D4]'
                          }`}
                        />
                        {!collapsed && <span className="truncate">{item.label}</span>}
                      </div>
                      {!collapsed && (
                        <div className="flex items-center gap-1.5 shrink-0">
                          {item.badge && (
                            <span className="rounded-md bg-[#D8B268]/18 border border-[#D8B268]/45 px-1.5 py-0.2 text-[9px] font-bold text-[#F0C985]">
                              {item.badge}
                            </span>
                          )}
                          {showUnread && (
                            <span className="flex h-4.5 min-w-4.5 items-center justify-center rounded-full bg-[#F0525A] px-1.5 font-mono-num text-[10px] font-bold text-white">
                              {unreadNotifications > 99 ? '99+' : unreadNotifications}
                            </span>
                          )}
                        </div>
                      )}
                      {collapsed && showUnread && (
                        <span className="absolute top-1 right-1 h-2 w-2 rounded-full bg-[#F0525A]" />
                      )}
                    </button>
                  );
                })}
              </div>
            );
          })}
        </nav>
      </div>

      {/* Compact Institutional Status Footer */}
      {!collapsed && (
        <div className="p-2.5 border-t border-[rgba(148,176,212,0.1)]">
          <div className="rounded-xl border border-[#D8B268]/30 bg-gradient-to-br from-[#142238] via-[#0F192B] to-[#070D18] p-2.5 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <Crown className="h-3.5 w-3.5 text-[#D8B268]" />
                <span className="text-[11px] font-bold tracking-wider text-[#F0C985]">DBS PRO</span>
              </div>
              <span
                className={`font-mono-num text-[10px] font-bold ${
                  dashboard?.environment === 'LIVE' ? 'text-[#F0525A]' : 'text-[#1ED3D4]'
                }`}
              >
                {dashboard?.environment || 'READY'}
              </span>
            </div>
            <div className="flex items-center justify-between text-[10px] text-[#92A4BC] font-mono-num">
              <span>Single Cycle Lock</span>
              <span className="text-[#16C784] font-semibold">ENFORCED</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[#050911] text-[#EEF3F9] overflow-x-hidden">
      {/* Desktop & Landscape Tablet Collapsible Sidebar (>=1024px / lg) */}
      <aside
        className={`hidden lg:block shrink-0 sticky top-0 h-screen transition-[width] duration-200 ${
          sidebarCollapsed ? 'w-[70px]' : 'w-[248px]'
        }`}
      >
        {renderSidebarContent(sidebarCollapsed)}
      </aside>

      {/* Portrait Tablet & Mobile Slide-Over Drawer (<1024px) */}
      {mobileDrawerOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70"
            onClick={() => setMobileDrawerOpen(false)}
          />
          <div className="relative z-50 w-72 max-w-[84vw] h-full shadow-2xl">
            <button
              type="button"
              onClick={() => setMobileDrawerOpen(false)}
              aria-label="Tutup navigasi"
              className="absolute top-3 right-3 z-50 rounded-lg border border-[rgba(148,176,212,0.2)] bg-[#0F192B] p-1.5 text-[#EEF3F9]"
            >
              <X className="h-4 w-4" />
            </button>
            {renderSidebarContent(false)}
          </div>
        </div>
      )}

      {/* Command Palette Quick Jump Modal (Ctrl/Cmd + K) */}
      {paletteOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Quick Navigation"
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 pt-16 sm:pt-24 px-4"
          onClick={() => setPaletteOpen(false)}
        >
          <div
            className="w-full max-w-md rounded-2xl border border-[#D8B268]/40 bg-[#0A111E] shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2.5 border-b border-[rgba(148,176,212,0.12)] px-3.5 py-2.5">
              <Search className="h-4 w-4 text-[#D8B268] shrink-0" />
              <input
                type="text"
                autoFocus
                placeholder="Cari modul (Dashboard, AI, Risk, Lot, VPS...)"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full bg-transparent text-xs text-[#EEF3F9] placeholder-[#64768E] focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setPaletteOpen(false)}
                className="rounded-md border border-[rgba(148,176,212,0.2)] px-1.5 py-0.5 text-[10px] text-[#92A4BC]"
              >
                ESC
              </button>
            </div>
            <div className="max-h-72 overflow-y-auto p-2 space-y-0.5">
              {filteredItems.length === 0 ? (
                <p className="py-6 text-center text-xs text-[#64768E]">Modul tidak ditemukan.</p>
              ) : (
                filteredItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.key}
                      type="button"
                      onClick={() => handleSelectNav(item)}
                      className="flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-xs text-[#EEF3F9] hover:bg-[#142238] cursor-pointer"
                    >
                      <span className="flex items-center gap-2.5">
                        <Icon className="h-4 w-4 text-[#D8B268]" />
                        <span className="font-medium">{item.label}</span>
                      </span>
                      <span className="text-[10px] tracking-wider text-[#64768E]">{item.section}</span>
                    </button>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* Main Content Column */}
      <div className="flex flex-1 flex-col min-w-0">
        {/* Top Institutional Header */}
        <header className="sticky top-0 z-30 border-b border-[rgba(148,176,212,0.12)] bg-[#0A111E]/95">
          {/* Primary Header Bar */}
          <div className="flex items-center justify-between gap-2.5 px-3 sm:px-5 py-2.5">
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(true)}
                aria-label="Buka menu navigasi"
                className="lg:hidden flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[rgba(148,176,212,0.16)] bg-[#0F192B] text-[#EEF3F9] hover:border-[#D8B268]/50 cursor-pointer"
              >
                <Menu className="h-4 w-4" />
              </button>

              <div className="lg:hidden h-8 w-8 shrink-0 rounded-lg border border-[#D8B268]/35 bg-[#0F192B] p-0.5">
                <img
                  src="/brand/dbs-trade-logo.png"
                  alt="DBS TRADE"
                  className="h-full w-full object-contain"
                />
              </div>

              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="hidden sm:inline text-xs text-[#92A4BC]">{greeting}</span>
                  <span className="font-display text-sm font-extrabold text-[#EEF3F9] truncate">
                    {user.full_name}
                  </span>
                  <span className="hidden sm:inline-flex items-center gap-1 rounded-full border border-[#D8B268]/45 bg-[#D8B268]/14 px-2 py-0.5 text-[9px] font-bold tracking-wider text-[#F0C985]">
                    <Crown className="h-2.5 w-2.5" /> PRO
                  </span>
                </div>
                <p className="hidden md:block text-[10px] tracking-wider text-[#64768E]">
                  Control • Monitor • Execute • Analyze
                </p>
              </div>
            </div>

            {/* Live Telemetry Status Pills (Strictly Real Backend Data) */}
            <div className="hidden xl:flex items-center gap-1.5">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                  wsConnected
                    ? 'border-[#16C784]/35 bg-[#16C784]/10 text-[#16C784]'
                    : 'border-[#F0B949]/40 bg-[#F0B949]/10 text-[#F0B949]'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    wsConnected ? 'bg-[#16C784] animate-live-dot' : 'bg-[#F0B949]'
                  }`}
                />
                {wsConnected ? 'Backend Live' : 'WS Reconnecting'}
              </span>

              {dashboard && (
                <>
                  <button
                    type="button"
                    onClick={() => onNavigate('vps-monitor', { navKey: 'vps-monitor' })}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold cursor-pointer transition ${
                      eaOnline
                        ? 'border-[#1ED3D4]/35 bg-[#1E3D34]/50 text-[#1ED3D4]'
                        : 'border-[#F0525A]/40 bg-[#F0525A]/10 text-[#F0525A]'
                    }`}
                  >
                    <Cpu className="h-3 w-3" />
                    MT5 {eaOnline ? 'Connected' : dashboard.vps_ea_status}
                  </button>

                  <button
                    type="button"
                    onClick={() => onNavigate('trading', { navKey: 'trading' })}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold cursor-pointer transition ${
                      dashboard.auto_trading_enabled
                        ? 'border-[#16C784]/35 bg-[#16C784]/10 text-[#16C784]'
                        : 'border-[rgba(148,176,212,0.18)] bg-[#0F192B] text-[#92A4BC]'
                    }`}
                  >
                    <Activity className="h-3 w-3" />
                    EA {dashboard.auto_trading_enabled ? 'Running' : 'Standby'}
                  </button>

                  <button
                    type="button"
                    onClick={() => onNavigate('ai-center', { navKey: 'ai-center' })}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold cursor-pointer transition ${
                      aiOff
                        ? 'border-[#F0525A]/40 bg-[#F0525A]/10 text-[#F0525A]'
                        : 'border-[#D8B268]/40 bg-[#D8B268]/12 text-[#F0C985]'
                    }`}
                  >
                    <BrainCircuit className="h-3 w-3" />
                    {aiModeLabel}
                  </button>
                </>
              )}
            </div>

            {/* Right Utility Controls */}
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                aria-label="Cari modul (Ctrl+K)"
                title="Cari modul (Ctrl+K)"
                className="flex h-9 items-center gap-1.5 rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#0F192B] px-2.5 text-[#92A4BC] hover:text-[#EEF3F9] hover:border-[#D8B268]/40 transition cursor-pointer"
              >
                <Search className="h-3.5 w-3.5" />
                <span className="hidden md:inline font-mono-num text-[10px] text-[#64768E]">⌘K</span>
              </button>

              <button
                type="button"
                onClick={onRefresh}
                aria-label="Segarkan data"
                title="Segarkan data"
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#0F192B] text-[#1ED3D4] hover:border-[#1ED3D4]/45 transition cursor-pointer"
              >
                <RefreshCw className={`h-4 w-4 ${isRefreshing ? 'animate-spin' : ''}`} />
              </button>

              <button
                type="button"
                onClick={() => onNavigate('notifications', { navKey: 'notifications' })}
                aria-label="Notifikasi"
                className="relative flex h-9 w-9 items-center justify-center rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#0F192B] text-[#92A4BC] hover:text-[#EEF3F9] hover:border-[#D8B268]/40 transition cursor-pointer"
              >
                <Bell className="h-4 w-4" />
                {unreadNotifications > 0 && (
                  <span className="absolute -top-1 -right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-[#F0525A] px-1 font-mono-num text-[9px] font-bold text-white">
                    {unreadNotifications > 99 ? '99+' : unreadNotifications}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={onLogout}
                title="Keluar"
                aria-label="Keluar dari akun"
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-[rgba(148,176,212,0.14)] bg-[#0F192B] text-[#92A4BC] hover:text-[#F0525A] hover:border-[#F0525A]/45 transition cursor-pointer"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Secondary Live Market Strip (Active Broker Symbol Only — Zero Fabricated Quotes) */}
          {dashboard && (
            <div className="flex items-center justify-between gap-3 border-t border-[rgba(148,176,212,0.08)] bg-[#070D18]/90 px-3 sm:px-5 py-1.5 text-[11px]">
              <div className="flex items-center gap-3 overflow-x-auto no-scrollbar min-w-0 font-mono-num">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[10px] font-bold shrink-0 ${
                    eaOnline
                      ? 'bg-[#1E3D34]/70 text-[#16C784] border border-[#16C784]/30'
                      : 'bg-[#F0B949]/12 text-[#F0B949] border border-[#F0B949]/30'
                  }`}
                >
                  <Radio className="h-3 w-3" />
                  {eaOnline ? 'MARKET LIVE' : 'EA IDLE'}
                </span>

                <span className="font-bold text-[#F0C985] shrink-0">{dashboard.active_symbol}</span>

                <span className="text-[#92A4BC] shrink-0">
                  Bid <strong className="text-[#EEF3F9]">{fmtQuote(liveBid)}</strong>
                </span>
                <span className="text-[#92A4BC] shrink-0">
                  Ask <strong className="text-[#EEF3F9]">{fmtQuote(liveAsk)}</strong>
                </span>
                <span className="hidden sm:inline text-[#92A4BC] shrink-0">
                  Spread{' '}
                  <strong className="text-[#D8B268]">
                    {liveSpread != null ? `${liveSpread.toFixed(1)} pts` : '—'}
                  </strong>
                </span>
                <span
                  className={`hidden md:inline rounded px-1.5 py-0.2 text-[10px] font-bold shrink-0 ${
                    dashboard.environment === 'LIVE'
                      ? 'bg-[#F0525A]/15 text-[#F0525A]'
                      : 'bg-[#1ED3D4]/12 text-[#1ED3D4]'
                  }`}
                >
                  {dashboard.environment}
                </span>
              </div>

              <div className="hidden md:flex items-center gap-3 shrink-0 font-mono-num text-[10px] text-[#92A4BC]">
                {syncAgeSec != null && (
                  <span className={syncAgeSec > 90 && !wsConnected ? 'text-[#F0B949]' : 'text-[#64768E]'}>
                    Sync {syncAgeSec < 5 ? 'baru saja' : `${syncAgeSec}d lalu`}
                  </span>
                )}
                <span>{clockText}</span>
              </div>
            </div>
          )}
        </header>

        {/* Page Body */}
        <main className="flex-1 p-3 sm:p-4 lg:p-5 pb-20 md:pb-6 max-w-[1720px] w-full mx-auto">
          {children}
        </main>

        {/* Mobile Bottom Navigation (<768px) with Android Safe Area Support */}
        <nav
          aria-label="Navigasi Cepat Mobile"
          className="md:hidden fixed bottom-0 left-0 right-0 z-30 border-t border-[rgba(148,176,212,0.15)] bg-[#0A111E]/98 px-1.5 pt-1.5 pb-[max(0.375rem,env(safe-area-inset-bottom))]"
        >
          <div className="grid grid-cols-5 gap-1">
            {MOBILE_BOTTOM_KEYS.map((key) => {
              const cfg = NAV_ITEMS.find((n) => n.key === key)!;
              const Icon = cfg.icon;
              const active = resolvedNavKey === cfg.key;
              return (
                <button
                  key={cfg.key}
                  type="button"
                  onClick={() => handleSelectNav(cfg)}
                  className={`flex flex-col items-center justify-center gap-0.5 rounded-xl py-1.5 text-[10px] font-semibold transition cursor-pointer ${
                    active ? 'text-[#F0C985] bg-[#1A2B45]/90 border border-[#D8B268]/30' : 'text-[#92A4BC]'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  <span className="truncate">{cfg.shortLabel}</span>
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => setMobileDrawerOpen(true)}
              className={`relative flex flex-col items-center justify-center gap-0.5 rounded-xl py-1.5 text-[10px] font-semibold transition cursor-pointer ${
                mobileDrawerOpen ? 'text-[#F0C985] bg-[#1A2B45]/90' : 'text-[#92A4BC]'
              }`}
            >
              <Menu className="h-4 w-4" />
              <span className="truncate">Menu</span>
              {unreadNotifications > 0 && (
                <span className="absolute top-1 right-3 h-2 w-2 rounded-full bg-[#F0525A]" />
              )}
            </button>
          </div>
        </nav>
      </div>
    </div>
  );
};
