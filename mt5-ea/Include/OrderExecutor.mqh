//+------------------------------------------------------------------+
//| OrderExecutor.mqh — Pending Limit Execution Only (NO Market)     |
//+------------------------------------------------------------------+
#ifndef __DBS_TRADE_ORDER_EXECUTOR_MQH__
#define __DBS_TRADE_ORDER_EXECUTOR_MQH__

#include <Trade\Trade.mqh>
#include "BrokerValidator.mqh"
#include "StateStore.mqh"

class CDbsOrderExecutor
{
private:
   CTrade m_trade;

public:
   void Init()
   {
      m_trade.SetExpertMagicNumber(InpMagicNumber);
      m_trade.SetAsyncMode(false);
   }

   bool ExecutePendingLimit(
      const DbsTradeCommand &cmd,
      CDbsStateStore &store,
      ulong &ticket_out,
      uint &retcode_out,
      string &message_out
   )
   {
      ticket_out = 0;
      retcode_out = 0;
      message_out = "";

      if(store.HasExecuted(cmd.command_id))
      {
         retcode_out = TRADE_RETCODE_DONE;
         message_out = "DUPLICATE_COMMAND_BLOCKED_LOCALLY";
         return false;
      }

      string reject_reason = "";
      if(!ValidatePendingLimitCommand(cmd, reject_reason))
      {
         retcode_out = TRADE_RETCODE_REJECT;
         message_out = reject_reason;
         return false;
      }

      int digits = (int)SymbolInfoInteger(cmd.symbol, SYMBOL_DIGITS);
      double price = NormalizeDouble(cmd.entry_price, digits);
      double sl    = NormalizeDouble(cmd.stop_loss, digits);
      double tp    = NormalizeDouble(cmd.take_profit, digits);

      m_trade.SetDeviationInPoints(cmd.deviation_points);

      bool sent = false;
      if(cmd.order_type == "BUY_LIMIT")
      {
         sent = m_trade.BuyLimit(
            cmd.volume,
            price,
            cmd.symbol,
            sl,
            tp,
            ORDER_TIME_SPECIFIED,
            cmd.expires_at_utc,
            "DBS:" + StringSubstr(cmd.setup_id, 0, 16)
         );
      }
      else if(cmd.order_type == "SELL_LIMIT")
      {
         sent = m_trade.SellLimit(
            cmd.volume,
            price,
            cmd.symbol,
            sl,
            tp,
            ORDER_TIME_SPECIFIED,
            cmd.expires_at_utc,
            "DBS:" + StringSubstr(cmd.setup_id, 0, 16)
         );
      }
      else
      {
         // Hard invariant: NEVER place a market order under any circumstance.
         retcode_out = TRADE_RETCODE_INVALID;
         message_out = "MARKET_ORDERS_PERMANENTLY_DISABLED";
         return false;
      }

      retcode_out = m_trade.ResultRetcode();
      message_out = m_trade.ResultRetcodeDescription();
      ticket_out  = m_trade.ResultOrder();

      if(sent && (retcode_out == TRADE_RETCODE_DONE || retcode_out == TRADE_RETCODE_PLACED))
      {
         store.MarkExecuted(cmd.command_id);
         return true;
      }
      return false;
   }

   bool CancelPendingOrdersForSymbol(const string symbol, uint &retcode_out, string &message_out)
   {
      bool ok = true;
      retcode_out = TRADE_RETCODE_DONE;
      message_out = "CANCELLED";
      for(int i = OrdersTotal() - 1; i >= 0; i--)
      {
         ulong ticket = OrderGetTicket(i);
         if(ticket == 0) continue;
         if(OrderGetString(ORDER_SYMBOL) == symbol && OrderGetInteger(ORDER_MAGIC) == InpMagicNumber)
         {
            if(!m_trade.OrderDelete(ticket))
            {
               ok = false;
               retcode_out = m_trade.ResultRetcode();
               message_out = m_trade.ResultRetcodeDescription();
            }
         }
      }
      return ok;
   }

   bool CloseOpenPositionsForSymbol(const string symbol, uint &retcode_out, string &message_out)
   {
      // Only invoked on explicit user-confirmed Emergency Stop close command from backend!
      bool ok = true;
      retcode_out = TRADE_RETCODE_DONE;
      message_out = "CLOSED";
      for(int i = PositionsTotal() - 1; i >= 0; i--)
      {
         ulong ticket = PositionGetTicket(i);
         if(ticket == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) == symbol && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
         {
            if(!m_trade.PositionClose(ticket))
            {
               ok = false;
               retcode_out = m_trade.ResultRetcode();
               message_out = m_trade.ResultRetcodeDescription();
            }
         }
      }
      return ok;
   }
};

#endif // __DBS_TRADE_ORDER_EXECUTOR_MQH__
