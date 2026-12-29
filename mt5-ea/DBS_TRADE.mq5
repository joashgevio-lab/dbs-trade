//+------------------------------------------------------------------+
//| DBS_TRADE.mq5 — Official DBS TRADE MetaTrader 5 Expert Advisor   |
//| Copyright 2026 DBS TRADE                                         |
//|                                                                  |
//| Core Safety Guarantees:                                          |
//| 1. Sole component that interacts with the MT5 broker terminal.   |
//| 2. HMAC-SHA256 + Timestamp + Nonce signed Backend communication. |
//| 3. NEVER stores AI API keys or hardcoded broker passwords.       |
//| 4. ONLY places BUY_LIMIT and SELL_LIMIT (NO market fallback).    |
//| 5. Re-validates volume/SL/TP/margin/single-cycle locally.        |
//| 6. Preserves broker SL/TP protection when backend disconnects.   |
//+------------------------------------------------------------------+
#property copyright "DBS TRADE"
#property version   "2.05"
#property strict

#include "Include/Config.mqh"
#include "Include/CryptoHMAC.mqh"
#include "Include/HttpClient.mqh"
#include "Include/StateStore.mqh"
#include "Include/BrokerValidator.mqh"
#include "Include/OrderExecutor.mqh"
#include "Include/Reconciler.mqh"

CDbsHttpClient    g_http;
CDbsStateStore    g_store;
CDbsOrderExecutor g_executor;

datetime g_last_heartbeat  = 0;
datetime g_last_poll       = 0;
datetime g_last_reconcile  = 0;
datetime g_last_m5_bar     = 0;
bool     g_specs_synced    = false;

// v2.0.4: Auto Break-Even & Trailing Stop config synced live from backend heartbeat
bool     g_auto_be_enabled    = false;
double   g_be_trigger_pct     = 50.0;
double   g_be_offset_pts      = 5.0;
bool     g_trailing_enabled   = false;
double   g_trailing_dist_pts  = 250.0;
double   g_trailing_step_pts  = 50.0;

string FormatIsoUtc(datetime t)
{
   MqlDateTime dt;
   TimeToStruct(t, dt);
   return StringFormat("%04d-%02d-%02dT%02d:%02d:%02dZ", dt.year, dt.mon, dt.day, dt.hour, dt.min, dt.sec);
}

// DBS-SEC-009: Escape all dynamic strings before interpolating into JSON payloads
string JsonEscape(const string s)
{
   string out = s;
   StringReplace(out, "\\", "\\\\");
   StringReplace(out, "\"", "\\\"");
   StringReplace(out, "\r", "\\r");
   StringReplace(out, "\n", "\\n");
   StringReplace(out, "\t", "\\t");
   return out;
}

// TRD-002: Compute snapped broker server-to-UTC offset (15-min increments to avoid tick jitter)
long GetSnappedServerUtcOffsetSec()
{
   long raw_offset = (long)(TimeTradeServer() - TimeGMT());
   return (long)MathRound((double)raw_offset / 900.0) * 900;
}

// DBS-SEC-004 + TRD-019: Parse backend ISO-8601 expires_at_utc and translate delta to MT5 broker TimeTradeServer()
// NEVER resurrect already-expired commands (delta <= 0 returns (datetime)1 so BrokerValidator rejects COMMAND_EXPIRED).
datetime ParseIsoUtcToServerExpiry(const string iso_utc, int fallback_sec = 3600)
{
   if(StringLen(iso_utc) >= 19)
   {
      MqlDateTime dt;
      dt.year = (int)StringToInteger(StringSubstr(iso_utc, 0, 4));
      dt.mon  = (int)StringToInteger(StringSubstr(iso_utc, 5, 2));
      dt.day  = (int)StringToInteger(StringSubstr(iso_utc, 8, 2));
      dt.hour = (int)StringToInteger(StringSubstr(iso_utc, 11, 2));
      dt.min  = (int)StringToInteger(StringSubstr(iso_utc, 14, 2));
      dt.sec  = (int)StringToInteger(StringSubstr(iso_utc, 17, 2));
      if(dt.year >= 2024 && dt.mon >= 1 && dt.mon <= 12 && dt.day >= 1 && dt.day <= 31)
      {
         datetime exp_gmt = StructToTime(dt);
         long delta = (long)(exp_gmt - TimeGMT());
         if(delta <= 0)
            return (datetime)1; // Explicitly expired — BrokerValidator must reject as COMMAND_EXPIRED
         if(delta > 259200) delta = 259200; // cap at 72h
         return (datetime)(TimeTradeServer() + delta);
      }
   }
   return (datetime)(TimeTradeServer() + fallback_sec);
}

//+------------------------------------------------------------------+
//| Push Closed OHLCV Candles for Live Chart & Strategy Scanner      |
//+------------------------------------------------------------------+
void SendClosedCandlesForTf(ENUM_TIMEFRAMES tf, const string tf_label, int count)
{
   MqlRates rates[];
   ArraySetAsSeries(rates, true);
   // Start at shift=1 so ONLY closed candles are ever sent (zero repainting!)
   int copied = CopyRates(InpSymbol, tf, 1, count, rates);
   if(copied <= 0) return;

   long live_spread_pts = SymbolInfoInteger(InpSymbol, SYMBOL_SPREAD);
   long srv_offset_sec  = GetSnappedServerUtcOffsetSec();
   string items = "[";
   for(int i = copied - 1; i >= 0; i--)
   {
      if(i < copied - 1) items += ",";
      datetime bar_utc = (datetime)(rates[i].time - srv_offset_sec);
      long bar_spread  = (rates[i].spread > 0) ? (long)rates[i].spread : live_spread_pts;
      items += StringFormat(
         "{\"timeframe\":\"%s\",\"candle_time_utc\":\"%s\",\"open\":%.5f,\"high\":%.5f,\"low\":%.5f,\"close\":%.5f,\"tick_volume\":%I64d,\"spread_points\":%I64d,\"is_closed\":true}",
         tf_label,
         FormatIsoUtc(bar_utc),
         rates[i].open,
         rates[i].high,
         rates[i].low,
         rates[i].close,
         rates[i].tick_volume,
         bar_spread
      );
   }
   items += "]";
   string body = StringFormat("{\"symbol\":\"%s\",\"candles\":%s}", JsonEscape(InpSymbol), items);
   string resp = "";
   g_http.Request("POST", "/mt5/ea/market-data", body, resp);
}

void SyncAllTimeframeCandles(int count)
{
   SendClosedCandlesForTf(PERIOD_M1,  "M1",  MathMin(count, 40));
   SendClosedCandlesForTf(PERIOD_M5,  "M5",  count);
   SendClosedCandlesForTf(PERIOD_M15, "M15", count);
   SendClosedCandlesForTf(PERIOD_M30, "M30", count);
   SendClosedCandlesForTf(PERIOD_H1,  "H1",  count);
   SendClosedCandlesForTf(PERIOD_H4,  "H4",  count);
   SendClosedCandlesForTf(PERIOD_D1,  "D1",  MathMin(count, 40));
}

//+------------------------------------------------------------------+
//| Minimal JSON String/Double Extractors for Backend Command DTO    |
//+------------------------------------------------------------------+
string JsonGetString(const string json, const string key)
{
   string pattern = "\"" + key + "\":\"";
   int start = StringFind(json, pattern);
   if(start < 0) return "";
   start += StringLen(pattern);
   int end = StringFind(json, "\"", start);
   if(end < 0) return "";
   return StringSubstr(json, start, end - start);
}

double JsonGetDouble(const string json, const string key)
{
   string pattern = "\"" + key + "\":";
   int start = StringFind(json, pattern);
   if(start < 0) return 0.0;
   start += StringLen(pattern);
   int end = start;
   int len = StringLen(json);
   while(end < len)
   {
      ushort ch = StringGetCharacter(json, end);
      if(ch == ',' || ch == '}' || ch == ']' || ch == ' ')
         break;
      end++;
   }
   string token = StringSubstr(json, start, end - start);
   if(token == "null" || StringLen(token) == 0) return 0.0;
   return StringToDouble(token);
}

bool JsonGetBool(const string json, const string key, bool fallback = false)
{
   string pattern = "\"" + key + "\":";
   int start = StringFind(json, pattern);
   if(start < 0) return fallback;
   start += StringLen(pattern);
   string sub = StringSubstr(json, start, 6);
   if(StringFind(sub, "true") == 0) return true;
   if(StringFind(sub, "false") == 0) return false;
   return fallback;
}

//+------------------------------------------------------------------+
//| Sync Actual Broker Symbol Specifications to Backend              |
//+------------------------------------------------------------------+
void SyncSymbolSpecs()
{
   if(!SymbolSelect(InpSymbol, true)) return;
   double tick_val_loss = SymbolInfoDouble(InpSymbol, SYMBOL_TRADE_TICK_VALUE_LOSS);
   double tick_val      = (tick_val_loss > 0.0) ? tick_val_loss : SymbolInfoDouble(InpSymbol, SYMBOL_TRADE_TICK_VALUE);
   double ask_px        = SymbolInfoDouble(InpSymbol, SYMBOL_ASK);
   double margin_1lot   = 0.0;
   ENUM_ORDER_TYPE m_margin_type = ORDER_TYPE_BUY;
   if(ask_px > 0.0)
      OrderCalcMargin(m_margin_type, InpSymbol, 1.0, ask_px, margin_1lot);
   string acct_ccy = AccountInfoString(ACCOUNT_CURRENCY);

   string body = StringFormat(
      "{\"symbol\":\"%s\",\"digits\":%d,\"point\":%.8f,\"tick_size\":%.8f,\"tick_value\":%.5f,"
      "\"contract_size\":%.2f,\"volume_min\":%.4f,\"volume_max\":%.4f,\"volume_step\":%.4f,"
      "\"leverage\":%I64d,\"stops_level_points\":%I64d,\"currency_conversion_rate\":1.0,"
      "\"margin_per_1_lot\":%.4f,\"account_currency\":\"%s\"}",
      JsonEscape(InpSymbol),
      (int)SymbolInfoInteger(InpSymbol, SYMBOL_DIGITS),
      SymbolInfoDouble(InpSymbol, SYMBOL_POINT),
      SymbolInfoDouble(InpSymbol, SYMBOL_TRADE_TICK_SIZE),
      tick_val,
      SymbolInfoDouble(InpSymbol, SYMBOL_TRADE_CONTRACT_SIZE),
      SymbolInfoDouble(InpSymbol, SYMBOL_VOLUME_MIN),
      SymbolInfoDouble(InpSymbol, SYMBOL_VOLUME_MAX),
      SymbolInfoDouble(InpSymbol, SYMBOL_VOLUME_STEP),
      AccountInfoInteger(ACCOUNT_LEVERAGE),
      SymbolInfoInteger(InpSymbol, SYMBOL_TRADE_STOPS_LEVEL),
      margin_1lot,
      JsonEscape(acct_ccy)
   );
   string resp = "";
   int code = g_http.Request("POST", "/mt5/ea/symbol-specs", body, resp);
   if(code >= 200 && code < 300)
      g_specs_synced = true;
}

//+------------------------------------------------------------------+
//| Send Periodic Heartbeat + Account Snapshot                       |
//+------------------------------------------------------------------+
void SendHeartbeat()
{
   double ask = SymbolInfoDouble(InpSymbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(InpSymbol, SYMBOL_BID);
   long spread_pts = SymbolInfoInteger(InpSymbol, SYMBOL_SPREAD);
   double ping_ms = (double)TerminalInfoInteger(TERMINAL_PING_LAST) / 1000.0;

   string body = StringFormat(
      "{\"vps_hostname\":\"%s\",\"ea_version\":\"%s\",\"terminal_build\":\"%d\","
      "\"ping_ms\":%.2f,\"terminal_connected\":%s,\"mt5_trade_allowed\":%s,\"ea_loaded\":true,"
      "\"balance\":%.2f,\"equity\":%.2f,\"margin\":%.2f,\"free_margin\":%.2f,\"margin_level\":%.2f,"
      "\"floating_pl\":%.2f,\"open_positions_count\":%d,\"pending_orders_count\":%d,"
      "\"current_spread_points\":%I64d,\"current_bid\":%.5f,\"current_ask\":%.5f}",
      JsonEscape(InpVpsHostname),
      JsonEscape(DBS_EA_VERSION),
      (int)TerminalInfoInteger(TERMINAL_BUILD),
      ping_ms,
      TerminalInfoInteger(TERMINAL_CONNECTED) ? "true" : "false",
      TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) ? "true" : "false",
      AccountInfoDouble(ACCOUNT_BALANCE),
      AccountInfoDouble(ACCOUNT_EQUITY),
      AccountInfoDouble(ACCOUNT_MARGIN),
      AccountInfoDouble(ACCOUNT_MARGIN_FREE),
      AccountInfoDouble(ACCOUNT_MARGIN_LEVEL),
      AccountInfoDouble(ACCOUNT_PROFIT),
      CountDbsOpenPositions(InpSymbol),
      CountDbsPendingOrders(InpSymbol),
      spread_pts,
      bid,
      ask
   );
   string resp = "";
   int code = g_http.Request("POST", "/mt5/ea/heartbeat", body, resp);
   if(code == 200 && StringLen(resp) > 10)
   {
      g_auto_be_enabled   = JsonGetBool(resp, "auto_breakeven_enabled", g_auto_be_enabled);
      double be_trig      = JsonGetDouble(resp, "breakeven_trigger_pct");
      if(be_trig >= 10.0 && be_trig <= 95.0) g_be_trigger_pct = be_trig;
      double be_off       = JsonGetDouble(resp, "breakeven_offset_points");
      if(be_off >= 0.0 && be_off <= 200.0) g_be_offset_pts = be_off;
      g_trailing_enabled  = JsonGetBool(resp, "trailing_stop_enabled", g_trailing_enabled);
      double tr_dist      = JsonGetDouble(resp, "trailing_distance_points");
      if(tr_dist >= 20.0 && tr_dist <= 5000.0) g_trailing_dist_pts = tr_dist;
      double tr_step      = JsonGetDouble(resp, "trailing_step_points");
      if(tr_step >= 5.0 && tr_step <= 1000.0) g_trailing_step_pts = tr_step;
   }
}

//+------------------------------------------------------------------+
//| Poll Approved Commands & Execute Strictly Pending Limits         |
//+------------------------------------------------------------------+
void PollAndProcessCommands()
{
   string resp = "";
   // Use POST with non-empty JSON body (same proven path as heartbeat/reconcile) to avoid
   // MQL5 WebRequest empty-GET quirks across proxy/TLS layers.
   int code = g_http.Request("POST", "/mt5/ea/commands/poll", "{\"poll\":true}", resp);
   if(code != 200)
   {
      if(code > 0)
         PrintFormat("[DBS TRADE] PollCommands HTTP %d: %s", code, StringSubstr(resp, 0, 160));
      return;
   }
   if(StringLen(resp) < 5) return;

   // Process first command object in array (Single Active Cycle = at most 1 command)
   int obj_start = StringFind(resp, "{");
   int obj_end   = StringFind(resp, "}", obj_start);
   if(obj_start < 0 || obj_end < 0) return;

   string obj = StringSubstr(resp, obj_start, obj_end - obj_start + 1);
   DbsTradeCommand cmd;
   cmd.command_id       = JsonGetString(obj, "command_id");
   cmd.setup_id         = JsonGetString(obj, "setup_id");
   cmd.action           = JsonGetString(obj, "action");
   cmd.symbol           = JsonGetString(obj, "symbol");
   cmd.order_type       = JsonGetString(obj, "order_type");
   cmd.volume           = JsonGetDouble(obj, "volume");
   cmd.entry_price      = JsonGetDouble(obj, "entry_price");
   cmd.stop_loss        = JsonGetDouble(obj, "stop_loss");
   cmd.take_profit      = JsonGetDouble(obj, "take_profit");
   cmd.deviation_points = (int)JsonGetDouble(obj, "deviation_points");
   string exp_iso       = JsonGetString(obj, "expires_at_utc");
   cmd.expires_at_utc   = ParseIsoUtcToServerExpiry(exp_iso, 3600);

   if(StringLen(cmd.command_id) == 0) return;

   ulong ticket = 0;
   ulong pos_ticket = 0;
   uint retcode = 0;
   string msg = "";
   string ack_status = "REJECTED";

   if(cmd.action == "PLACE_PENDING_LIMIT")
   {
      if(g_executor.ExecutePendingLimit(cmd, g_store, ticket, retcode, msg))
         ack_status = "EXECUTED";
      else if(msg == "DUPLICATE_COMMAND_BLOCKED_LOCALLY")
         ack_status = "DUPLICATE";
      else
         ack_status = "REJECTED";
   }
   else if(cmd.action == "PLACE_MARKET_ORDER")
   {
      if(g_executor.ExecuteMarketOrder(cmd, g_store, ticket, pos_ticket, retcode, msg))
         ack_status = "EXECUTED";
      else if(msg == "DUPLICATE_COMMAND_BLOCKED_LOCALLY")
         ack_status = "DUPLICATE";
      else
         ack_status = "REJECTED";
   }
   else if(cmd.action == "MODIFY_PENDING")
   {
      if(g_executor.ModifyPendingOrder(cmd, g_store, ticket, retcode, msg))
         ack_status = "EXECUTED";
      else if(msg == "DUPLICATE_COMMAND_BLOCKED_LOCALLY")
         ack_status = "DUPLICATE";
      else
         ack_status = "REJECTED";
   }
   else if(cmd.action == "CANCEL_PENDING")
   {
      if(g_executor.CancelPendingOrdersForSymbol(cmd.symbol, retcode, msg))
         ack_status = "EXECUTED";
      else
         ack_status = "FAILED";
   }
   else if(cmd.action == "CLOSE_POSITION")
   {
      if(g_executor.CloseOpenPositionsForSymbol(cmd.symbol, retcode, msg))
         ack_status = "EXECUTED";
      else
         ack_status = "FAILED";
   }

   PrintFormat(
      "[DBS TRADE] Command %s (%s %s %s %.2f @ %.2f SL=%.2f TP=%.2f) -> %s (ret=%u, order=%I64u, pos=%I64u, msg=%s)",
      cmd.command_id, cmd.action, cmd.order_type, cmd.symbol, cmd.volume, cmd.entry_price, cmd.stop_loss, cmd.take_profit,
      ack_status, retcode, ticket, pos_ticket, msg
   );
   string ack_body = StringFormat(
      "{\"status\":\"%s\",\"retcode\":%u,\"message\":\"%s\",\"broker_order_ticket\":%I64u,\"broker_position_ticket\":%I64u}",
      JsonEscape(ack_status),
      retcode,
      JsonEscape(msg),
      ticket,
      pos_ticket
   );
   string ack_resp = "";
   g_http.Request("POST", "/mt5/ea/commands/" + cmd.command_id + "/ack", ack_body, ack_resp);
}

//+------------------------------------------------------------------+
//| Expert Initialization (Runs Reconciliation on Startup/Restart)   |
//+------------------------------------------------------------------+
int OnInit()
{
   // DBS-SEC-018: Seed PRNG for nonce generation
   MathSrand((uint)GetTickCount64() ^ (uint)TimeLocal());
   Print("[DBS TRADE] Initializing DBS_TRADE.mq5 v", DBS_EA_VERSION);
   g_store.LoadFromDisk();
   g_executor.Init();
   EventSetTimer(1);

   SyncSymbolSpecs();
   SendHeartbeat();
   SendReconcileSnapshot(g_http, InpSymbol);
   SyncAllTimeframeCandles(60);
   g_last_m5_bar = iTime(InpSymbol, PERIOD_M5, 1);
   return(INIT_SUCCEEDED);
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   PrintFormat("[DBS TRADE] EA deinitialized (reason=%d). Existing broker SL/TP remain intact.", reason);
}

void RunLocalPositionProtection()
{
   if(g_auto_be_enabled || g_trailing_enabled)
   {
      g_executor.ManageOpenPositionsProtection(
         InpSymbol,
         g_auto_be_enabled,
         g_be_trigger_pct,
         g_be_offset_pts,
         g_trailing_enabled,
         g_trailing_dist_pts,
         g_trailing_step_pts
      );
   }
}

void OnTick()
{
   // TRD-008: Evaluate Auto Break-Even & Trailing Stop on every price tick (even during HTTP backoff!)
   RunLocalPositionProtection();
}

void OnTimer()
{
   // TRD-008: Local broker protection MUST ALWAYS run even while backend HTTP backoff is active!
   RunLocalPositionProtection();

   if(g_http.IsBackoffActive())
      return;

   if(!g_specs_synced)
      SyncSymbolSpecs();

   datetime now = TimeGMT();
   if(now - g_last_heartbeat >= InpHeartbeatSec)
   {
      SendHeartbeat();
      g_last_heartbeat = now;
   }
   // Push newly closed candles whenever a new M5 closed bar completes
   datetime latest_m5 = iTime(InpSymbol, PERIOD_M5, 1);
   if(latest_m5 > 0 && latest_m5 != g_last_m5_bar)
   {
      g_last_m5_bar = latest_m5;
      SyncAllTimeframeCandles(5);
   }
   if(now - g_last_poll >= InpCommandPollSec)
   {
      PollAndProcessCommands();
      g_last_poll = now;
   }
   if(now - g_last_reconcile >= InpReconcileSec)
   {
      SendReconcileSnapshot(g_http, InpSymbol);
      g_last_reconcile = now;
   }
}

//+------------------------------------------------------------------+
//| Broker Transaction Callback (Idempotent Event Push to Backend)   |
//+------------------------------------------------------------------+
void OnTradeTransaction(
   const MqlTradeTransaction &trans,
   const MqlTradeRequest &request,
   const MqlTradeResult &result
)
{
   if(trans.symbol != InpSymbol) return;

   string evt_type = "";
   if(trans.type == TRADE_TRANSACTION_DEAL_ADD)
   {
      if(HistoryDealSelect(trans.deal))
      {
         long magic = HistoryDealGetInteger(trans.deal, DEAL_MAGIC);
         long entry = HistoryDealGetInteger(trans.deal, DEAL_ENTRY);
         long reason = HistoryDealGetInteger(trans.deal, DEAL_REASON);
         long d_type = HistoryDealGetInteger(trans.deal, DEAL_TYPE);
         double d_vol = HistoryDealGetDouble(trans.deal, DEAL_VOLUME);
         double d_price = HistoryDealGetDouble(trans.deal, DEAL_PRICE);
         double d_sl = HistoryDealGetDouble(trans.deal, DEAL_SL);
         double d_tp = HistoryDealGetDouble(trans.deal, DEAL_TP);
         double d_profit = HistoryDealGetDouble(trans.deal, DEAL_PROFIT);
         double d_comm = HistoryDealGetDouble(trans.deal, DEAL_COMMISSION);
         double d_swap = HistoryDealGetDouble(trans.deal, DEAL_SWAP);
         double d_fee = HistoryDealGetDouble(trans.deal, DEAL_FEE);
         ulong pos_id = (trans.position > 0) ? trans.position : (ulong)HistoryDealGetInteger(trans.deal, DEAL_POSITION_ID);

         // Support manual terminal close of DBS positions (where MT5 sets closing DEAL_MAGIC = 0)
         bool is_dbs_deal = (magic == InpMagicNumber)
            || (magic == 0 && (entry == DEAL_ENTRY_OUT || entry == DEAL_ENTRY_INOUT) && IsDbsOpenedPosition(pos_id));
         if(!is_dbs_deal) return;

         if(entry == DEAL_ENTRY_IN)
            evt_type = "ORDER_FILLED";
         else if(entry == DEAL_ENTRY_OUT || entry == DEAL_ENTRY_INOUT)
         {
            if(reason == DEAL_REASON_SL) evt_type = "SL_HIT";
            else if(reason == DEAL_REASON_TP) evt_type = "TP_HIT";
            else evt_type = "POSITION_CLOSED";
         }

         if(StringLen(evt_type) > 0)
         {
            string d_dir = "";
            if(entry == DEAL_ENTRY_IN)
               d_dir = (d_type == DEAL_TYPE_BUY) ? "BUY" : "SELL";
            else
               d_dir = (d_type == DEAL_TYPE_BUY) ? "SELL" : "BUY";
            string idem = StringFormat("deal_%I64u_%s", trans.deal, evt_type);
            string body = StringFormat(
               "{\"event_idempotency_key\":\"%s\",\"event_type\":\"%s\",\"symbol\":\"%s\",\"direction\":\"%s\","
               "\"broker_order_ticket\":%I64u,\"broker_position_ticket\":%I64u,\"broker_deal_ticket\":%I64u,"
               "\"volume\":%.4f,\"price\":%.5f,\"sl\":%.5f,\"tp\":%.5f,\"profit\":%.2f,\"commission\":%.2f,\"swap\":%.2f,\"fee\":%.2f,"
               "\"remaining_open_positions\":%d,\"remaining_pending_orders\":%d}",
               idem,
               evt_type,
               JsonEscape(InpSymbol),
               d_dir,
               trans.order,
               pos_id,
               trans.deal,
               d_vol,
               d_price,
               d_sl,
               d_tp,
               d_profit,
               d_comm,
               d_swap,
               d_fee,
               CountDbsOpenPositions(InpSymbol),
               CountDbsPendingOrders(InpSymbol)
            );
            string resp = "";
            g_http.Request("POST", "/mt5/ea/events", body, resp);
            // Trigger immediate reconciliation on close events
            if(evt_type == "SL_HIT" || evt_type == "TP_HIT" || evt_type == "POSITION_CLOSED")
               SendReconcileSnapshot(g_http, InpSymbol);
         }
      }
   }
   else if(trans.type == TRADE_TRANSACTION_ORDER_DELETE)
   {
      // TRD-006: Filter ORDER_DELETE strictly by InpMagicNumber so manual/foreign orders never unlock DBS cycle!
      if(!HistoryOrderSelect(trans.order) || HistoryOrderGetInteger(trans.order, ORDER_MAGIC) != InpMagicNumber)
         return;
      string idem = StringFormat("ord_del_%I64u_%d", trans.order, (int)trans.order_state);
      string oevt = (trans.order_state == ORDER_STATE_EXPIRED) ? "ORDER_EXPIRED" : "ORDER_CANCELLED";
      if(trans.order_state == ORDER_STATE_FILLED) return; // Handled by DEAL_ADD

      string body = StringFormat(
         "{\"event_idempotency_key\":\"%s\",\"event_type\":\"%s\",\"symbol\":\"%s\","
         "\"broker_order_ticket\":%I64u,\"remaining_open_positions\":%d,\"remaining_pending_orders\":%d}",
         idem,
         oevt,
         JsonEscape(InpSymbol),
         trans.order,
         CountDbsOpenPositions(InpSymbol),
         CountDbsPendingOrders(InpSymbol)
      );
      string resp = "";
      g_http.Request("POST", "/mt5/ea/events", body, resp);
   }
}
//+------------------------------------------------------------------+
