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

      // Fallback to GTC if broker rejects ORDER_TIME_SPECIFIED expiration
      if(!sent && retcode_out == TRADE_RETCODE_INVALID_EXPIRATION)
      {
         if(cmd.order_type == "BUY_LIMIT")
            sent = m_trade.BuyLimit(cmd.volume, price, cmd.symbol, sl, tp, ORDER_TIME_GTC, 0, "DBS:" + StringSubstr(cmd.setup_id, 0, 16));
         else if(cmd.order_type == "SELL_LIMIT")
            sent = m_trade.SellLimit(cmd.volume, price, cmd.symbol, sl, tp, ORDER_TIME_GTC, 0, "DBS:" + StringSubstr(cmd.setup_id, 0, 16));
         retcode_out = m_trade.ResultRetcode();
         message_out = m_trade.ResultRetcodeDescription();
         ticket_out  = m_trade.ResultOrder();
      }

      if(sent && (retcode_out == TRADE_RETCODE_DONE || retcode_out == TRADE_RETCODE_PLACED))
      {
         store.MarkExecuted(cmd.command_id);
         return true;
      }
      return false;
   }

   bool ModifyPendingOrder(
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
      if(!ValidateModifyPendingCommand(cmd, ticket_out, reject_reason))
      {
         retcode_out = TRADE_RETCODE_REJECT;
         message_out = reject_reason;
         return false;
      }

      int digits = (int)SymbolInfoInteger(cmd.symbol, SYMBOL_DIGITS);
      double price = NormalizeDouble(cmd.entry_price, digits);
      double sl    = NormalizeDouble(cmd.stop_loss, digits);
      double tp    = NormalizeDouble(cmd.take_profit, digits);

      bool ok = m_trade.OrderModify(
         ticket_out,
         price,
         sl,
         tp,
         ORDER_TIME_SPECIFIED,
         cmd.expires_at_utc
      );
      retcode_out = m_trade.ResultRetcode();
      message_out = m_trade.ResultRetcodeDescription();
      if(ok && (retcode_out == TRADE_RETCODE_DONE || retcode_out == TRADE_RETCODE_PLACED))
      {
         store.MarkExecuted(cmd.command_id);
         return true;
      }
      return false;
   }

   ENUM_ORDER_TYPE_FILLING ResolveFillingMode(const string symbol)
   {
      long filling = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);
      if((filling & SYMBOL_FILLING_FOK) == SYMBOL_FILLING_FOK)
         return ORDER_FILLING_FOK;
      if((filling & SYMBOL_FILLING_IOC) == SYMBOL_FILLING_IOC)
         return ORDER_FILLING_IOC;
      return ORDER_FILLING_RETURN;
   }

   bool ExecuteMarketOrder(
      const DbsTradeCommand &cmd,
      CDbsStateStore &store,
      ulong &order_ticket_out,
      ulong &pos_ticket_out,
      uint &retcode_out,
      string &message_out
   )
   {
      // Separated v2.0.2 opt-in Market Execution path (NEVER used as fallback for missed pending limits!)
      order_ticket_out = 0;
      pos_ticket_out = 0;
      retcode_out = 0;
      message_out = "";

      if(store.HasExecuted(cmd.command_id))
      {
         retcode_out = TRADE_RETCODE_DONE;
         message_out = "DUPLICATE_COMMAND_BLOCKED_LOCALLY";
         return false;
      }

      string reject_reason = "";
      if(!ValidateMarketOrderCommand(cmd, reject_reason))
      {
         retcode_out = TRADE_RETCODE_REJECT;
         message_out = reject_reason;
         return false;
      }

      int digits = (int)SymbolInfoInteger(cmd.symbol, SYMBOL_DIGITS);
      bool is_buy = (cmd.order_type == "BUY_NOW");
      double live_price = is_buy ? SymbolInfoDouble(cmd.symbol, SYMBOL_ASK) : SymbolInfoDouble(cmd.symbol, SYMBOL_BID);

      MqlTradeRequest req;
      MqlTradeResult  res;
      ZeroMemory(req);
      ZeroMemory(res);

      req.action       = TRADE_ACTION_DEAL;
      req.symbol       = cmd.symbol;
      req.volume       = cmd.volume;
      req.type         = is_buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
      req.price        = NormalizeDouble(live_price, digits);
      req.sl           = NormalizeDouble(cmd.stop_loss, digits);
      req.tp           = NormalizeDouble(cmd.take_profit, digits);
      req.deviation    = (ulong)((cmd.deviation_points > 0) ? cmd.deviation_points : 25);
      req.magic        = InpMagicNumber;
      req.type_filling = ResolveFillingMode(cmd.symbol);
      req.comment      = "DBS_MKT:" + StringSubstr(cmd.setup_id, 0, 14);

      bool sent = OrderSend(req, res);
      retcode_out = res.retcode;
      message_out = res.comment;
      order_ticket_out = res.order;
      pos_ticket_out = (res.order > 0) ? res.order : res.deal;

      if(sent && (retcode_out == TRADE_RETCODE_DONE || retcode_out == TRADE_RETCODE_PLACED))
      {
         store.MarkExecuted(cmd.command_id);
         if(StringLen(message_out) == 0) message_out = "MARKET_ORDER_EXECUTED";
         return true;
      }
      if(StringLen(message_out) == 0) message_out = "MARKET_ORDER_REJECTED";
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
