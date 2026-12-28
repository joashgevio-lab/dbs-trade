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
   return out;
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
         OrderGetString(ORDER_SYMBOL),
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
         PositionGetString(POSITION_SYMBOL),
         dir,
         PositionGetDouble(POSITION_VOLUME),
         PositionGetDouble(POSITION_PRICE_OPEN),
         PositionGetDouble(POSITION_SL),
         PositionGetDouble(POSITION_TP),
         PositionGetDouble(POSITION_PROFIT)
      );
   }
   pos_json += "]";

   // v2.0.4: Auto-sync recent closed MT5 deals (last 7 days, capped at 30) so Trade History & Reports match broker truth 100%
   string deals_json = "[";
   bool first_deal = true;
   int synced_count = 0;
   datetime now_srv = TimeCurrent();
   if(now_srv > 0 && HistorySelect(now_srv - 7 * 86400, now_srv + 3600))
   {
      int total_deals = HistoryDealsTotal();
      for(int i = total_deals - 1; i >= 0 && synced_count < 30; i--)
      {
         ulong d_ticket = HistoryDealGetTicket(i);
         if(d_ticket == 0) continue;
         if(HistoryDealGetString(d_ticket, DEAL_SYMBOL) != symbol) continue;
         long d_magic = HistoryDealGetInteger(d_ticket, DEAL_MAGIC);
         if(d_magic != InpMagicNumber) continue;
         long d_entry = HistoryDealGetInteger(d_ticket, DEAL_ENTRY);
         if(d_entry != DEAL_ENTRY_OUT && d_entry != DEAL_ENTRY_INOUT) continue;

         long d_type = HistoryDealGetInteger(d_ticket, DEAL_TYPE);
         string d_dir = (d_type == DEAL_TYPE_BUY) ? "BUY" : "SELL";
         string d_entry_str = (d_entry == DEAL_ENTRY_INOUT) ? "INOUT" : "OUT";
         datetime d_time = (datetime)HistoryDealGetInteger(d_ticket, DEAL_TIME);
         // Translate broker server time to approximate UTC using current server-GMT offset
         long srv_offset = (long)(TimeTradeServer() - TimeGMT());
         datetime d_time_utc = (datetime)(d_time - srv_offset);

         if(!first_deal) deals_json += ",";
         first_deal = false;
         deals_json += StringFormat(
            "{\"deal_ticket\":%I64u,\"order_ticket\":%I64u,\"position_ticket\":%I64u,\"symbol\":\"%s\",\"entry_type\":\"%s\",\"direction\":\"%s\",\"volume\":%.4f,\"price\":%.5f,\"commission\":%.2f,\"swap\":%.2f,\"profit\":%.2f,\"fee\":%.2f,\"deal_time_utc\":\"%s\",\"comment\":\"%s\"}",
            d_ticket,
            (ulong)HistoryDealGetInteger(d_ticket, DEAL_ORDER),
            (ulong)HistoryDealGetInteger(d_ticket, DEAL_POSITION_ID),
            ReconcilerEscapeJson(HistoryDealGetString(d_ticket, DEAL_SYMBOL)),
            d_entry_str,
            d_dir,
            HistoryDealGetDouble(d_ticket, DEAL_VOLUME),
            HistoryDealGetDouble(d_ticket, DEAL_PRICE),
            HistoryDealGetDouble(d_ticket, DEAL_COMMISSION),
            HistoryDealGetDouble(d_ticket, DEAL_SWAP),
            HistoryDealGetDouble(d_ticket, DEAL_PROFIT),
            HistoryDealGetDouble(d_ticket, DEAL_FEE),
            ReconcilerFormatIsoUtc(d_time_utc),
            ReconcilerEscapeJson(HistoryDealGetString(d_ticket, DEAL_COMMENT))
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
