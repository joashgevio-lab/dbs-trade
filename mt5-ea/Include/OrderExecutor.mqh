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
      m_trade.SetTypeFilling(ResolveFillingMode(cmd.symbol));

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

      // TRD-014 + SEC-005: Treat TRADE_RETCODE_DONE_PARTIAL (10010) as executed & resolve real DEAL_POSITION_ID
      if(sent && (retcode_out == TRADE_RETCODE_DONE || retcode_out == TRADE_RETCODE_PLACED || retcode_out == TRADE_RETCODE_DONE_PARTIAL))
      {
         if(res.deal > 0 && HistoryDealSelect(res.deal))
         {
            long real_pos_id = HistoryDealGetInteger(res.deal, DEAL_POSITION_ID);
            if(real_pos_id > 0)
               pos_ticket_out = (ulong)real_pos_id;
         }
         store.MarkExecuted(cmd.command_id);
         if(StringLen(message_out) == 0)
            message_out = (retcode_out == TRADE_RETCODE_DONE_PARTIAL) ? "MARKET_ORDER_PARTIAL_EXECUTED" : "MARKET_ORDER_EXECUTED";
         return true;
      }
      if(StringLen(message_out) == 0) message_out = "MARKET_ORDER_REJECTED";
      return false;
   }

   bool CancelPendingOrdersForSymbol(const string symbol, uint &retcode_out, string &message_out)
   {
      bool ok = true;
      int cancelled_count = 0;
      retcode_out = TRADE_RETCODE_DONE;
      message_out = "CANCELLED";
      for(int i = OrdersTotal() - 1; i >= 0; i--)
      {
         ulong ticket = OrderGetTicket(i);
         if(ticket == 0) continue;
         if(OrderGetString(ORDER_SYMBOL) == symbol && OrderGetInteger(ORDER_MAGIC) == InpMagicNumber)
         {
            bool del_ok = m_trade.OrderDelete(ticket);
            uint rc = m_trade.ResultRetcode();
            if(!del_ok || (rc != TRADE_RETCODE_DONE && rc != TRADE_RETCODE_PLACED))
            {
               ok = false;
               retcode_out = rc;
               message_out = m_trade.ResultRetcodeDescription();
            }
            else
            {
               cancelled_count++;
            }
         }
      }
      if(ok && cancelled_count == 0)
      {
         retcode_out = TRADE_RETCODE_REJECT;
         message_out = "NO_MATCHING_PENDING_ORDER";
         return false;
      }
      return ok;
   }

   bool CloseOpenPositionsForSymbol(const string symbol, uint &retcode_out, string &message_out)
   {
      // Only invoked on explicit user-confirmed Emergency Stop close command from backend!
      // TRD-005: Always set broker-compatible filling mode & slippage deviation before PositionClose()
      m_trade.SetTypeFilling(ResolveFillingMode(symbol));
      m_trade.SetDeviationInPoints(50);
      bool ok = true;
      int closed_count = 0;
      retcode_out = TRADE_RETCODE_DONE;
      message_out = "CLOSED";
      for(int i = PositionsTotal() - 1; i >= 0; i--)
      {
         ulong ticket = PositionGetTicket(i);
         if(ticket == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) == symbol && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
         {
            bool close_ok = m_trade.PositionClose(ticket);
            uint rc = m_trade.ResultRetcode();
            if(!close_ok || (rc != TRADE_RETCODE_DONE && rc != TRADE_RETCODE_DONE_PARTIAL && rc != TRADE_RETCODE_PLACED))
            {
               ok = false;
               retcode_out = rc;
               message_out = m_trade.ResultRetcodeDescription();
            }
            else
            {
               closed_count++;
            }
         }
      }
      if(ok && closed_count == 0)
      {
         message_out = "NO_OPEN_POSITION_FOUND";
      }
      return ok;
   }

   // v2.0.4: Auto Break-Even (e.g. at 50% progress toward TP) & Trailing Stop for open positions
   void ManageOpenPositionsProtection(
      const string symbol,
      bool auto_be_enabled,
      double be_trigger_pct,
      double be_offset_pts,
      bool trailing_enabled,
      double trail_dist_pts,
      double trail_step_pts
   )
   {
      if(!auto_be_enabled && !trailing_enabled) return;
      if(!TerminalInfoInteger(TERMINAL_CONNECTED) || !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED)) return;

      double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
      int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
      if(point <= 0) return;

      long stops_pts = SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
      long freeze_pts = SymbolInfoInteger(symbol, SYMBOL_TRADE_FREEZE_LEVEL);
      double min_dist = (double)MathMax(stops_pts, freeze_pts) * point;
      double freeze_dist = (double)freeze_pts * point;
      double bid = SymbolInfoDouble(symbol, SYMBOL_BID);
      double ask = SymbolInfoDouble(symbol, SYMBOL_ASK);
      if(bid <= 0 || ask <= 0) return;

      int total = PositionsTotal();
      for(int i = 0; i < total; i++)
      {
         ulong ticket = PositionGetTicket(i);
         if(ticket == 0) continue;
         if(PositionGetString(POSITION_SYMBOL) != symbol || PositionGetInteger(POSITION_MAGIC) != InpMagicNumber)
            continue;

         long pos_type = PositionGetInteger(POSITION_TYPE);
         double open_px = PositionGetDouble(POSITION_PRICE_OPEN);
         double cur_sl  = PositionGetDouble(POSITION_SL);
         double cur_tp  = PositionGetDouble(POSITION_TP);
         double ref_px  = (pos_type == POSITION_TYPE_BUY) ? bid : ask;
         // TRD-008: Respect broker FREEZE_LEVEL on existing SL/TP before modifying position
         if(freeze_dist > 0.0)
         {
            if((cur_sl > 0.0 && MathAbs(ref_px - cur_sl) < freeze_dist)
               || (cur_tp > 0.0 && MathAbs(ref_px - cur_tp) < freeze_dist))
               continue;
         }
         double best_sl = cur_sl;
         string reason  = "";

         if(pos_type == POSITION_TYPE_BUY)
         {
            // 1. Auto Break-Even when profit reaches be_trigger_pct% toward TP
            if(auto_be_enabled && cur_tp > open_px)
            {
               double target_dist = cur_tp - open_px;
               double progress = bid - open_px;
               if(progress >= target_dist * (be_trigger_pct / 100.0))
               {
                  double be_sl = NormalizeDouble(open_px + be_offset_pts * point, digits);
                  if((best_sl <= 0.0 || be_sl > best_sl + (point * 0.5)) && (bid - be_sl) >= min_dist)
                  {
                     best_sl = be_sl;
                     reason = "AUTO_BREAKEVEN";
                  }
               }
            }
            // 2. Trailing Stop (only moves SL higher into profit, never backward)
            if(trailing_enabled && trail_dist_pts > 0)
            {
               double tr_sl = NormalizeDouble(bid - trail_dist_pts * point, digits);
               double min_improve = (best_sl > 0.0) ? (best_sl + trail_step_pts * point) : open_px;
               if(tr_sl > open_px && tr_sl >= min_improve && (bid - tr_sl) >= min_dist)
               {
                  best_sl = tr_sl;
                  reason = (StringLen(reason) > 0) ? "BE+TRAILING" : "TRAILING_STOP";
               }
            }
         }
         else if(pos_type == POSITION_TYPE_SELL)
         {
            // 1. Auto Break-Even when profit reaches be_trigger_pct% toward TP
            if(auto_be_enabled && cur_tp > 0.0 && open_px > cur_tp)
            {
               double target_dist = open_px - cur_tp;
               double progress = open_px - ask;
               if(progress >= target_dist * (be_trigger_pct / 100.0))
               {
                  double be_sl = NormalizeDouble(open_px - be_offset_pts * point, digits);
                  if((best_sl <= 0.0 || be_sl < best_sl - (point * 0.5)) && (be_sl - ask) >= min_dist)
                  {
                     best_sl = be_sl;
                     reason = "AUTO_BREAKEVEN";
                  }
               }
            }
            // 2. Trailing Stop (only moves SL lower into profit, never backward)
            if(trailing_enabled && trail_dist_pts > 0)
            {
               double tr_sl = NormalizeDouble(ask + trail_dist_pts * point, digits);
               double max_improve = (best_sl > 0.0) ? (best_sl - trail_step_pts * point) : open_px;
               if(tr_sl < open_px && (best_sl <= 0.0 || tr_sl <= max_improve) && (tr_sl - ask) >= min_dist)
               {
                  best_sl = tr_sl;
                  reason = (StringLen(reason) > 0) ? "BE+TRAILING" : "TRAILING_STOP";
               }
            }
         }

         if(StringLen(reason) > 0 && MathAbs(best_sl - cur_sl) >= (point * 0.5))
         {
            if(m_trade.PositionModify(ticket, best_sl, cur_tp) && m_trade.ResultRetcode() == TRADE_RETCODE_DONE)
            {
               PrintFormat(
                  "[DBS TRADE] %s updated SL on position #%I64u: %.2f -> %.2f (TP=%.2f)",
                  reason, ticket, cur_sl, best_sl, cur_tp
               );
            }
         }
      }
   }
};

#endif // __DBS_TRADE_ORDER_EXECUTOR_MQH__
