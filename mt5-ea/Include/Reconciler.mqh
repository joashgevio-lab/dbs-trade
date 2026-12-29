//+------------------------------------------------------------------+
//| Reconciler.mqh — Full Broker Snapshot Sync for DBS TRADE         |
//+------------------------------------------------------------------+
#ifndef __DBS_TRADE_RECONCILER_MQH__
#define __DBS_TRADE_RECONCILER_MQH__

#include "Config.mqh"
#include "HttpClient.mqh"

string ReconcilerFormatIsoUtc(datetime t)
{
   MqlDateTime dt;
   TimeToStruct(t, dt);
   return StringFormat("%04d-%02d-%02dT%02d:%02d:%02dZ", dt.year, dt.mon, dt.day, dt.hour, dt.min, dt.sec);
}

string ReconcilerEscapeJson(const string s)
{
   string out = s;
   StringReplace(out, "\\", "\\\\");
   StringReplace(out, "\"", "\\\"");
   StringReplace(out, "\r", " ");
   StringReplace(out, "\n", " ");
   StringReplace(out, "\t", " ");
   return out;
}

long ReconcilerSnappedServerOffsetSec()
{
   long raw_offset = (long)(TimeTradeServer() - TimeGMT());
   return (long)MathRound((double)raw_offset / 900.0) * 900;
}

// Verify whether an MT5 position_id was originally opened by DBS TRADE (handles manual terminal close where closing DEAL_MAGIC == 0)
bool IsDbsOpenedPosition(const ulong position_id)
{
   if(position_id == 0) return false;
   if(!HistorySelectByPosition(position_id)) return false;
   int n = HistoryDealsTotal();
   for(int i = 0; i < n; i++)
   {
      ulong t = HistoryDealGetTicket(i);
      if(t == 0) continue;
      if(HistoryDealGetInteger(t, DEAL_MAGIC) == InpMagicNumber)
         return true;
   }
   return false;
}

bool SendReconcileSnapshot(CDbsHttpClient &http, const string symbol)
{
   bool connected = (TerminalInfoInteger(TERMINAL_CONNECTED) != 0);
   string pending_json = "[";
   bool first_p = true;
   for(int i = 0; i < OrdersTotal(); i++)
   {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != symbol || OrderGetInteger(ORDER_MAGIC) != InpMagicNumber)
         continue;
      if(!first_p) pending_json += ",";
      first_p = false;
      pending_json += StringFormat(
         "{\"ticket\":%I64u,\"symbol\":\"%s\",\"volume\":%.4f,\"price_open\":%.5f,\"sl\":%.5f,\"tp\":%.5f}",
         ticket,
         ReconcilerEscapeJson(OrderGetString(ORDER_SYMBOL)),
         OrderGetDouble(ORDER_VOLUME_CURRENT),
         OrderGetDouble(ORDER_PRICE_OPEN),
         OrderGetDouble(ORDER_SL),
         OrderGetDouble(ORDER_TP)
      );
   }
   pending_json += "]";

   string pos_json = "[";
   bool first_pos = true;
   for(int i = 0; i < PositionsTotal(); i++)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != symbol || PositionGetInteger(POSITION_MAGIC) != InpMagicNumber)
         continue;
      if(!first_pos) pos_json += ",";
      first_pos = false;
      string dir = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? "BUY" : "SELL";
      pos_json += StringFormat(
         "{\"ticket\":%I64u,\"symbol\":\"%s\",\"direction\":\"%s\",\"volume\":%.4f,\"price_open\":%.5f,\"sl\":%.5f,\"tp\":%.5f,\"floating_profit\":%.2f}",
         ticket,
         ReconcilerEscapeJson(PositionGetString(POSITION_SYMBOL)),
         dir,
         PositionGetDouble(POSITION_VOLUME),
         PositionGetDouble(POSITION_PRICE_OPEN),
         PositionGetDouble(POSITION_SL),
         PositionGetDouble(POSITION_TP),
         PositionGetDouble(POSITION_PROFIT)
      );
   }
   pos_json += "]";

   // v2.0.5: Auto-sync recent closed MT5 deals (last 7 days, capped at 30) including manually-closed DBS positions
   string deals_json = "[";
   bool first_deal = true;
   int synced_count = 0;
   long srv_offset = ReconcilerSnappedServerOffsetSec();
   datetime now_srv = TimeCurrent();
   if(now_srv > 0 && HistorySelect(now_srv - 7 * 86400, now_srv + 3600))
   {
      // Pass 1: Snapshot deal fields BEFORE calling HistorySelectByPosition (which replaces MT5's active history cache)
      ulong  cand_tickets[];
      ulong  cand_orders[];
      ulong  cand_positions[];
      long   cand_magics[];
      string cand_symbols[];
      string cand_entries[];
      string cand_dirs[];
      double cand_vols[];
      double cand_prices[];
      double cand_comms[];
      double cand_swaps[];
      double cand_profits[];
      double cand_fees[];
      datetime cand_times_utc[];
      string cand_comments[];
      int cand_count = 0;

      int total_deals = HistoryDealsTotal();
      for(int i = total_deals - 1; i >= 0 && cand_count < 60; i--)
      {
         ulong d_ticket = HistoryDealGetTicket(i);
         if(d_ticket == 0) continue;
         if(HistoryDealGetString(d_ticket, DEAL_SYMBOL) != symbol) continue;
         long d_entry = HistoryDealGetInteger(d_ticket, DEAL_ENTRY);
         if(d_entry != DEAL_ENTRY_OUT && d_entry != DEAL_ENTRY_INOUT) continue;
         long d_magic = HistoryDealGetInteger(d_ticket, DEAL_MAGIC);
         if(d_magic != InpMagicNumber && d_magic != 0) continue;

         // BUG-015: In MT5, closing a BUY position generates a DEAL_TYPE_SELL OUT deal (and vice versa).
         long d_type = HistoryDealGetInteger(d_ticket, DEAL_TYPE);
         string d_dir = (d_type == DEAL_TYPE_BUY) ? "SELL" : "BUY";
         string d_entry_str = (d_entry == DEAL_ENTRY_INOUT) ? "INOUT" : "OUT";
         datetime d_time = (datetime)HistoryDealGetInteger(d_ticket, DEAL_TIME);
         datetime d_time_utc = (datetime)(d_time - srv_offset);

         ArrayResize(cand_tickets, cand_count + 1);
         ArrayResize(cand_orders, cand_count + 1);
         ArrayResize(cand_positions, cand_count + 1);
         ArrayResize(cand_magics, cand_count + 1);
         ArrayResize(cand_symbols, cand_count + 1);
         ArrayResize(cand_entries, cand_count + 1);
         ArrayResize(cand_dirs, cand_count + 1);
         ArrayResize(cand_vols, cand_count + 1);
         ArrayResize(cand_prices, cand_count + 1);
         ArrayResize(cand_comms, cand_count + 1);
         ArrayResize(cand_swaps, cand_count + 1);
         ArrayResize(cand_profits, cand_count + 1);
         ArrayResize(cand_fees, cand_count + 1);
         ArrayResize(cand_times_utc, cand_count + 1);
         ArrayResize(cand_comments, cand_count + 1);

         cand_tickets[cand_count]   = d_ticket;
         cand_orders[cand_count]    = (ulong)HistoryDealGetInteger(d_ticket, DEAL_ORDER);
         cand_positions[cand_count] = (ulong)HistoryDealGetInteger(d_ticket, DEAL_POSITION_ID);
         cand_magics[cand_count]    = d_magic;
         cand_symbols[cand_count]   = HistoryDealGetString(d_ticket, DEAL_SYMBOL);
         cand_entries[cand_count]   = d_entry_str;
         cand_dirs[cand_count]      = d_dir;
         cand_vols[cand_count]      = HistoryDealGetDouble(d_ticket, DEAL_VOLUME);
         cand_prices[cand_count]    = HistoryDealGetDouble(d_ticket, DEAL_PRICE);
         cand_comms[cand_count]     = HistoryDealGetDouble(d_ticket, DEAL_COMMISSION);
         cand_swaps[cand_count]     = HistoryDealGetDouble(d_ticket, DEAL_SWAP);
         cand_profits[cand_count]   = HistoryDealGetDouble(d_ticket, DEAL_PROFIT);
         cand_fees[cand_count]      = HistoryDealGetDouble(d_ticket, DEAL_FEE);
         cand_times_utc[cand_count] = d_time_utc;
         cand_comments[cand_count]  = HistoryDealGetString(d_ticket, DEAL_COMMENT);
         cand_count++;
      }

      // Pass 2: Emit confirmed DBS deals (including manual close where DEAL_MAGIC == 0 on a DBS position)
      for(int k = 0; k < cand_count && synced_count < 30; k++)
      {
         if(cand_magics[k] != InpMagicNumber && !IsDbsOpenedPosition(cand_positions[k]))
            continue;
         if(!first_deal) deals_json += ",";
         first_deal = false;
         deals_json += StringFormat(
            "{\"deal_ticket\":%I64u,\"order_ticket\":%I64u,\"position_ticket\":%I64u,\"symbol\":\"%s\",\"entry_type\":\"%s\",\"direction\":\"%s\",\"volume\":%.4f,\"price\":%.5f,\"commission\":%.2f,\"swap\":%.2f,\"profit\":%.2f,\"fee\":%.2f,\"deal_time_utc\":\"%s\",\"comment\":\"%s\"}",
            cand_tickets[k],
            cand_orders[k],
            cand_positions[k],
            ReconcilerEscapeJson(cand_symbols[k]),
            cand_entries[k],
            cand_dirs[k],
            cand_vols[k],
            cand_prices[k],
            cand_comms[k],
            cand_swaps[k],
            cand_profits[k],
            cand_fees[k],
            ReconcilerFormatIsoUtc(cand_times_utc[k]),
            ReconcilerEscapeJson(cand_comments[k])
         );
         synced_count++;
      }
   }
   deals_json += "]";

   string body = StringFormat(
      "{\"terminal_connected\":%s,\"pending_orders\":%s,\"open_positions\":%s,\"recent_deals\":%s}",
      connected ? "true" : "false",
      pending_json,
      pos_json,
      deals_json
   );

   string resp = "";
   int code = http.Request("POST", "/mt5/ea/reconcile-snapshot", body, resp);
   return (code >= 200 && code < 300);
}

#endif // __DBS_TRADE_RECONCILER_MQH__
