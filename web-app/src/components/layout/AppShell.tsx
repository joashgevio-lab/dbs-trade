import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard,
  SlidersHorizontal,
  Layers,
  BrainCircuit,
  CandlestickChart,
  History,
  ShieldCheck,
  Calculator,
  FlaskConical,
  Server,
  BarChart3,
  Bell,
  Settings,
  Menu,
  X,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  Crown,
  Check,
  LogOut,
  Search,
} from 'lucide-react';
import type { NavRoute, UserProfile } from '../../types/api';

export interface NavItemConfig {
  id: NavRoute;
  label: string;
  shortLabel: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: string;
}

export const NAV_ITEMS: NavItemConfig[] = [
  { id: 'dashboard', label: 'Dashboard', shortLabel: 'Home', icon: LayoutDashboard },
  { id: 'trading-mode', label: 'Trading Mode', shortLabel: 'Mode', icon: SlidersHorizontal },
  { id: 'strategies', label: 'Strategies', shortLabel: 'Strategy', icon: Layers },
  { id: 'ai-center', label: 'AI Center', shortLabel: 'AI', icon: BrainCircuit, badge: 'AI' },
  { id: 'trading', label: 'Trading', shortLabel: 'Trade', icon: CandlestickChart },
  { id: 'history', label: 'Trade History', shortLabel: 'History', icon: History },
  { id: 'risk', label: 'Risk Management', shortLabel: 'Risk', icon: ShieldCheck },
  { id: 'lot', label: 'Lot Management', shortLabel: 'Lot', icon: Calculator },
  { id: 'backtesting', label: 'Backtesting', shortLabel: 'Backtest', icon: FlaskConical },
  { id: 'vps-monitor', label: 'VPS / MT5 Monitor', shortLabel: 'VPS', icon: Server },
  { id: 'reports', label: 'Reports & Analytics', shortLabel: 'Reports', icon: BarChart3 },
  { id: 'notifications', label: 'Notifications', shortLabel: 'Alerts', icon: Bell },
  { id: 'settings', label: 'Settings', shortLabel: 'Settings', icon: Settings },
];

const MOBILE_BOTTOM_ROUTES: NavRoute[] = ['dashboard', 'trading', 'ai-center', 'risk', 'vps-monitor'];

interface AppShellProps {
  currentRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  user: UserProfile;
  unreadNotifications: number;
  wsConnected: boolean;
  isRefreshing: boolean;
  onRefresh: () => void;
  onLogout: () => void;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({
  currentRoute,
  onNavigate,
  user,
  unreadNotifications,
  wsConnected,
  isRefreshing,
  onRefresh,
  onLogout,
  children,
}) => {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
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
      setClockText(`${dateStr}  •  ${timeStr}`);
    };
    updateClock();
    const id = window.setInterval(updateClock, 1000);
    return () => window.clearInterval(id);
  }, []);

  const hour = new Date().getHours();
  const greeting =
    hour < 11 ? 'Selamat Pagi,' : hour < 15 ? 'Selamat Siang,' : hour < 19 ? 'Selamat Sore,' : 'Selamat Malam,';

  const filteredRoutes = searchQuery.trim()
    ? NAV_ITEMS.filter((n) => n.label.toLowerCase().includes(searchQuery.trim().toLowerCase()))
    : [];

  const handleNavClick = (route: NavRoute) => {
    onNavigate(route);
    setMobileDrawerOpen(false);
    setSearchOpen(false);
    setSearchQuery('');
  };

  const renderSidebarContent = (collapsed: boolean) => (
    <div className="flex h-full flex-col justify-between bg-[#0B1422] border-r border-[rgba(145,170,200,0.14)]">
      <div className="flex flex-col min-h-0 flex-1">
        {/* Brand Header preserving ORIGINAL DBS TRADE LOGO */}
        <div className="flex items-center justify-between gap-2 px-4 py-4 border-b border-[rgba(145,170,200,0.12)]">
          <button
            type="button"
            onClick={() => handleNavClick('dashboard')}
            className="flex items-center gap-3 min-w-0 text-left"
          >
            <div className="h-10 w-10 shrink-0 rounded-xl border border-[#D6AE63]/30 bg-[#102039] p-1">
              <img
                src="/brand/dbs-trade-logo.png"
                alt="DBS TRADE"
                className="h-full w-full object-contain"
              />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="font-display text-sm font-extrabold tracking-wider text-[#F0F4F8] truncate">
                    DBS TRADE
                  </span>
                </div>
                <p className="text-[10px] text-[#8998AC] truncate">Institutional Control PRO</p>
                <span className="mt-1 inline-flex items-center rounded-full border border-[#D6AE63]/45 bg-[#D6AE63]/15 px-2 py-0.5 text-[9px] font-bold tracking-wider text-[#D6AE63]">
                  PREMIUM v2.0
                </span>
              </div>
            )}
          </button>

          <button
            type="button"
            onClick={() => setSidebarCollapsed((c) => !c)}
            aria-label="Toggle sidebar"
            className="hidden xl:flex h-7 w-7 items-center justify-center rounded-lg border border-[rgba(145,170,200,0.14)] text-[#8998AC] hover:text-[#F0F4F8] hover:border-[#19C7C8]/40 transition"
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        {/* Navigation Links (All 13 Required Modules) */}
        <nav className="flex-1 overflow-y-auto px-2.5 py-3 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = currentRoute === item.id;
            const showUnread = item.id === 'notifications' && unreadNotifications > 0;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNavClick(item.id)}
                title={collapsed ? item.label : undefined}
                className={`group flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-left text-[13px] font-medium transition ${
                  active
                    ? 'bg-gradient-to-r from-[#D6AE63]/20 via-[#192D46]/90 to-[#142842]/70 text-[#F0F4F8] border border-[#D6AE63]/45 shadow-sm'
                    : 'text-[#8998AC] hover:bg-[#102039]/80 hover:text-[#F0F4F8] border border-transparent'
                }`}
              >
                <div className="flex items-center gap-3 min-w-0">
                  <Icon
                    className={`h-4 w-4 shrink-0 ${
                      active ? 'text-[#D6AE63]' : 'text-[#8998AC] group-hover:text-[#19C7C8]'
                    }`}
                  />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </div>
                {!collapsed && (
                  <div className="flex items-center gap-1.5 shrink-0">
                    {item.badge && (
                      <span className="rounded-md bg-[#D6AE63]/20 border border-[#D6AE63]/50 px-1.5 py-0.5 text-[10px] font-bold text-[#D6AE63]">
                        {item.badge}
                      </span>
                    )}
                    {showUnread && (
                      <span className="flex h-5 min-w-5 items-center justify-center rounded-full bg-[#EA5B62] px-1.5 text-[10px] font-bold text-white tabular-nums">
                        {unreadNotifications > 99 ? '99+' : unreadNotifications}
                      </span>
                    )}
                  </div>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Institutional Premium Status Card at Sidebar Bottom */}
      {!collapsed && (
        <div className="p-3 border-t border-[rgba(145,170,200,0.12)]">
          <div className="rounded-xl border border-[#D6AE63]/35 bg-gradient-to-br from-[#192D46] via-[#102039] to-[#0B1422] p-3 space-y-2">
            <div className="flex items-center gap-2">
              <Crown className="h-4 w-4 text-[#D6AE63]" />
              <span className="text-xs font-bold tracking-wider text-[#D6AE63]">DBS TRADE PREMIUM</span>
            </div>
            <ul className="space-y-1 text-[11px] text-[#8998AC]">
              {[
                'Auto Trade EA (MT5)',
                'BYOK AI Confirmation',
                'Single Cycle Lock',
                'Advanced Risk Guard',
              ].map((feat) => (
                <li key={feat} className="flex items-center gap-1.5">
                  <Check className="h-3 w-3 text-[#D6AE63] shrink-0" />
                  <span className="truncate">{feat}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[#070D17] text-[#F0F4F8] overflow-x-hidden">
      {/* Desktop Fixed Collapsible Sidebar (>=1280px / xl) */}
      <aside
        className={`hidden xl:block shrink-0 sticky top-0 h-screen transition-all duration-200 ${
          sidebarCollapsed ? 'w-[76px]' : 'w-[252px]'
        }`}
      >
        {renderSidebarContent(sidebarCollapsed)}
      </aside>

      {/* Tablet & Mobile Overlay Navigation Drawer */}
      {mobileDrawerOpen && (
        <div className="fixed inset-0 z-40 flex xl:hidden">
          <div
            className="fixed inset-0 bg-black/65 backdrop-blur-xs"
            onClick={() => setMobileDrawerOpen(false)}
          />
          <div className="relative z-50 w-72 max-w-[85vw] h-full">
            <button
              type="button"
              onClick={() => setMobileDrawerOpen(false)}
              aria-label="Close navigation"
              className="absolute top-3 right-3 z-50 rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#102039] p-1.5 text-[#F0F4F8]"
            >
              <X className="h-4 w-4" />
            </button>
            {renderSidebarContent(false)}
          </div>
        </div>
      )}

      {/* Main Content Workspace */}
      <div className="flex flex-1 flex-col min-w-0">
        {/* Compact Institutional Header */}
        <header className="sticky top-0 z-30 border-b border-[rgba(145,170,200,0.14)] bg-[#0B1422]/92 backdrop-blur-md px-3 sm:px-5 py-2.5">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(true)}
                aria-label="Open menu"
                className="xl:hidden flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[rgba(145,170,200,0.16)] bg-[#102039] text-[#F0F4F8] hover:border-[#19C7C8]/50"
              >
                <Menu className="h-4 w-4" />
              </button>

              <div className="xl:hidden h-8 w-8 shrink-0 rounded-lg border border-[#D6AE63]/30 bg-[#102039] p-0.5">
                <img
                  src="/brand/dbs-trade-logo.png"
                  alt="DBS TRADE"
                  className="h-full w-full object-contain"
                />
              </div>

              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="hidden sm:inline text-xs text-[#8998AC]">{greeting}</span>
                  <span className="font-display text-sm sm:text-base font-bold text-[#F0F4F8] truncate">
                    {user.full_name}
                  </span>
                  <span className="hidden md:inline-flex items-center gap-1 rounded-full border border-[#D6AE63]/45 bg-[#D6AE63]/15 px-2 py-0.5 text-[10px] font-bold text-[#D6AE63]">
                    <Crown className="h-3 w-3" /> PRO
                  </span>
                </div>
                <p className="hidden sm:block text-[11px] text-[#8998AC] tracking-wide">
                  Control • Monitor • Execute • Analyze
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <div className="hidden lg:flex items-center gap-2 rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#102039]/80 px-3 py-1.5 text-xs text-[#8998AC] tabular-nums">
                <span
                  className={`h-2 w-2 rounded-full ${wsConnected ? 'bg-[#16C784]' : 'bg-[#E8B85C]'}`}
                  title={wsConnected ? 'WebSocket Connected' : 'WebSocket Reconnecting'}
                />
                <span>{clockText}</span>
              </div>

              <div className="relative">
                <button
                  type="button"
                  onClick={() => setSearchOpen((v) => !v)}
                  aria-label="Quick search"
                  className="flex h-9 w-9 items-center justify-center rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#102039] text-[#8998AC] hover:text-[#F0F4F8] hover:border-[#19C7C8]/40 transition"
                >
                  <Search className="h-4 w-4" />
                </button>
                {searchOpen && (
                  <div className="absolute right-0 mt-2 w-64 rounded-xl border border-[rgba(145,170,200,0.2)] bg-[#0B1422] p-2.5 shadow-2xl z-50">
                    <input
                      type="text"
                      autoFocus
                      placeholder="Cari modul (AI, Risk, Lot...)"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      className="w-full rounded-lg border border-[rgba(145,170,200,0.2)] bg-[#102039] px-3 py-1.5 text-xs text-[#F0F4F8] focus:border-[#19C7C8] focus:outline-none"
                    />
                    {filteredRoutes.length > 0 && (
                      <div className="mt-2 max-h-48 overflow-y-auto space-y-1">
                        {filteredRoutes.map((r) => (
                          <button
                            key={r.id}
                            type="button"
                            onClick={() => handleNavClick(r.id)}
                            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs text-[#F0F4F8] hover:bg-[#192D46]"
                          >
                            <r.icon className="h-3.5 w-3.5 text-[#19C7C8]" />
                            {r.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>

              <button
                type="button"
                onClick={onRefresh}
                aria-label="Refresh data"
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#102039] text-[#19C7C8] hover:border-[#19C7C8]/50 transition"
              >
                <RefreshCw className={`h-4 w-4 ${isRefreshing ? 'animate-spin' : ''}`} />
              </button>

              <button
                type="button"
                onClick={() => handleNavClick('notifications')}
                aria-label="Notifications"
                className="relative flex h-9 w-9 items-center justify-center rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#102039] text-[#8998AC] hover:text-[#F0F4F8] transition"
              >
                <Bell className="h-4 w-4" />
                {unreadNotifications > 0 && (
                  <span className="absolute -top-1 -right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-[#EA5B62] px-1 text-[9px] font-bold text-white">
                    {unreadNotifications}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={onLogout}
                title="Logout"
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-[rgba(145,170,200,0.14)] bg-[#102039] text-[#8998AC] hover:text-[#EA5B62] hover:border-[#EA5B62]/40 transition"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          </div>
        </header>

        {/* Page Body */}
        <main className="flex-1 p-3 sm:p-4 lg:p-5 pb-20 md:pb-6 max-w-[1720px] w-full mx-auto">
          {children}
        </main>

        {/* Dedicated Mobile Bottom Navigation (360–767px) */}
        <nav className="md:hidden fixed bottom-0 left-0 right-0 z-30 border-t border-[rgba(145,170,200,0.16)] bg-[#0B1422]/96 backdrop-blur-md px-1 py-1.5">
          <div className="grid grid-cols-5 gap-1">
            {MOBILE_BOTTOM_ROUTES.map((routeId) => {
              const cfg = NAV_ITEMS.find((n) => n.id === routeId)!;
              const Icon = cfg.icon;
              const active = currentRoute === routeId;
              return (
                <button
                  key={routeId}
                  type="button"
                  onClick={() => handleNavClick(routeId)}
                  className={`flex flex-col items-center justify-center gap-0.5 rounded-lg py-1 text-[10px] font-medium transition ${
                    active ? 'text-[#D6AE63] bg-[#192D46]/70' : 'text-[#8998AC]'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  <span className="truncate">{cfg.shortLabel}</span>
                </button>
              );
            })}
          </div>
        </nav>
      </div>
    </div>
  );
};
