//+------------------------------------------------------------------+
//| Reconciler.mqh — Full Broker Snapshot Sync for DBS TRADE         |
//+------------------------------------------------------------------+
#ifndef __DBS_TRADE_RECONCILER_MQH__
#define __DBS_TRADE_RECONCILER_MQH__

#include "Config.mqh"
#include "HttpClient.mqh"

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

   string body = StringFormat(
      "{\"terminal_connected\":%s,\"pending_orders\":%s,\"open_positions\":%s}",
      connected ? "true" : "false",
      pending_json,
      pos_json
   );

   string resp = "";
   int code = http.Request("POST", "/mt5/ea/reconcile-snapshot", body, resp);
   return (code >= 200 && code < 300);
}

#endif // __DBS_TRADE_RECONCILER_MQH__
