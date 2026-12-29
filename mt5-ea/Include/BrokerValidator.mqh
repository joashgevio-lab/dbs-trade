//+------------------------------------------------------------------+
//| BrokerValidator.mqh — Strict Broker Re-Validation Before Order   |
//| Enforces: BUY_LIMIT/SELL_LIMIT ONLY, NO silent lot rounding,     |
//| stops_level, free margin, and single-active-cycle broker check.  |
//+------------------------------------------------------------------+
#ifndef __DBS_TRADE_BROKER_VALIDATOR_MQH__
#define __DBS_TRADE_BROKER_VALIDATOR_MQH__

#include "Config.mqh"

struct DbsTradeCommand
{
   string   command_id;
   string   setup_id;
   string   action;       // PLACE_PENDING_LIMIT | PLACE_MARKET_ORDER | MODIFY_PENDING | CANCEL_PENDING | CLOSE_POSITION
   string   symbol;
   string   order_type;   // BUY_LIMIT | SELL_LIMIT | BUY_NOW | SELL_NOW
   double   volume;
   double   entry_price;
   double   stop_loss;
   double   take_profit;
   int      deviation_points;
   datetime expires_at_utc;
};

int CountDbsPendingOrders(const string symbol)
{
   int count = 0;
   int total = OrdersTotal();
   for(int i = 0; i < total; i++)
   {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) == symbol && OrderGetInteger(ORDER_MAGIC) == InpMagicNumber)
         count++;
   }
   return count;
}

int CountDbsOpenPositions(const string symbol)
{
   int count = 0;
   int total = PositionsTotal();
   for(int i = 0; i < total; i++)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) == symbol && PositionGetInteger(POSITION_MAGIC) == InpMagicNumber)
         count++;
   }
   return count;
}

bool ValidatePendingLimitCommand(const DbsTradeCommand &cmd, string &reject_reason)
{
   reject_reason = "";

   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED))
   {
      reject_reason = "MT5_TERMINAL_TRADE_NOT_ALLOWED";
      return false;
   }

   if(cmd.symbol != InpSymbol)
   {
      reject_reason = "SYMBOL_MISMATCH_WITH_EA_INPUT";
      return false;
   }

   if(!SymbolSelect(cmd.symbol, true))
   {
      reject_reason = "SYMBOL_NOT_AVAILABLE";
      return false;
   }

   // Expiry guard (cmd.expires_at_utc is translated into MT5 TimeTradeServer())
   if(cmd.expires_at_utc > 0 && TimeTradeServer() >= cmd.expires_at_utc)
   {
      reject_reason = "COMMAND_EXPIRED";
      return false;
   }

   // Single Active Trade Cycle broker-side enforcement!
   if(CountDbsPendingOrders(cmd.symbol) > 0 || CountDbsOpenPositions(cmd.symbol) > 0)
   {
      reject_reason = "SINGLE_ACTIVE_CYCLE_VIOLATION_EXISTING_ORDER_OR_POSITION";
      return false;
   }

   // STRICT: Only BUY_LIMIT or SELL_LIMIT. NEVER market order!
   ENUM_ORDER_TYPE mql_type;
   if(cmd.order_type == "BUY_LIMIT")
      mql_type = ORDER_TYPE_BUY_LIMIT;
   else if(cmd.order_type == "SELL_LIMIT")
      mql_type = ORDER_TYPE_SELL_LIMIT;
   else
   {
      reject_reason = "FORBIDDEN_ORDER_TYPE_ONLY_LIMIT_ALLOWED";
      return false;
   }

   // Volume validation WITHOUT silent rounding!
   double vol_min  = SymbolInfoDouble(cmd.symbol, SYMBOL_VOLUME_MIN);
   double vol_max  = SymbolInfoDouble(cmd.symbol, SYMBOL_VOLUME_MAX);
   double vol_step = SymbolInfoDouble(cmd.symbol, SYMBOL_VOLUME_STEP);
   if(vol_step <= 0 || cmd.volume < vol_min - 1e-9 || cmd.volume > vol_max + 1e-9)
   {
      reject_reason = "VOLUME_OUT_OF_BROKER_LIMITS";
      return false;
   }
   double steps = (cmd.volume - vol_min) / vol_step;
   if(MathAbs(steps - MathRound(steps)) > 1e-5)
   {
      reject_reason = "VOLUME_STEP_MISMATCH_NO_SILENT_ROUNDING";
      return false;
   }

   // Mandatory Stop Loss & Take Profit geometry + current quote limit-side check
   double ask = SymbolInfoDouble(cmd.symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(cmd.symbol, SYMBOL_BID);
   double point = SymbolInfoDouble(cmd.symbol, SYMBOL_POINT);
   long stops_pts = SymbolInfoInteger(cmd.symbol, SYMBOL_TRADE_STOPS_LEVEL);
   double min_dist = stops_pts * point;

   if(cmd.stop_loss <= 0 || cmd.take_profit <= 0)
   {
      reject_reason = "SL_AND_TP_MANDATORY";
      return false;
   }

   if(mql_type == ORDER_TYPE_BUY_LIMIT)
   {
      if(!(cmd.stop_loss < cmd.entry_price && cmd.entry_price < cmd.take_profit))
      {
         reject_reason = "INVALID_BUY_LIMIT_SL_TP_GEOMETRY";
         return false;
      }
      // NEVER fallback to market if price already dropped to/below limit price!
      if(cmd.entry_price >= ask - min_dist)
      {
         reject_reason = "BUY_LIMIT_PRICE_INVALID_VS_ASK_NO_MARKET_FALLBACK";
         return false;
      }
      if((cmd.entry_price - cmd.stop_loss) < min_dist || (cmd.take_profit - cmd.entry_price) < min_dist)
      {
         reject_reason = "SL_OR_TP_VIOLATES_BROKER_STOPS_LEVEL";
         return false;
      }
   }
   else
   {
      if(!(cmd.take_profit < cmd.entry_price && cmd.entry_price < cmd.stop_loss))
      {
         reject_reason = "INVALID_SELL_LIMIT_SL_TP_GEOMETRY";
         return false;
      }
      // NEVER fallback to market if price already rose to/above limit price!
      if(cmd.entry_price <= bid + min_dist)
      {
         reject_reason = "SELL_LIMIT_PRICE_INVALID_VS_BID_NO_MARKET_FALLBACK";
         return false;
      }
      if((cmd.stop_loss - cmd.entry_price) < min_dist || (cmd.entry_price - cmd.take_profit) < min_dist)
      {
         reject_reason = "SL_OR_TP_VIOLATES_BROKER_STOPS_LEVEL";
         return false;
      }
   }

   // Margin check against actual broker calculation
   double required_margin = 0.0;
   if(!OrderCalcMargin(mql_type, cmd.symbol, cmd.volume, cmd.entry_price, required_margin))
   {
      reject_reason = "ORDER_CALC_MARGIN_FAILED";
      return false;
   }
   if(required_margin > AccountInfoDouble(ACCOUNT_MARGIN_FREE))
   {
      reject_reason = "INSUFFICIENT_FREE_MARGIN";
      return false;
   }

   return true;
}

bool ValidateModifyPendingCommand(const DbsTradeCommand &cmd, ulong &ticket_out, string &reject_reason)
{
   ticket_out = 0;
   reject_reason = "";

   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED))
   {
      reject_reason = "MT5_TERMINAL_TRADE_NOT_ALLOWED";
      return false;
   }
   if(cmd.symbol != InpSymbol)
   {
      reject_reason = "SYMBOL_MISMATCH_WITH_EA_INPUT";
      return false;
   }

   if(!SymbolSelect(cmd.symbol, true))
   {
      reject_reason = "SYMBOL_NOT_AVAILABLE";
      return false;
   }
   if(cmd.expires_at_utc > 0 && TimeTradeServer() >= cmd.expires_at_utc)
   {
      reject_reason = "COMMAND_EXPIRED";
      return false;
   }
   if(CountDbsOpenPositions(cmd.symbol) > 0)
   {
      reject_reason = "CANNOT_MODIFY_PENDING_WITH_OPEN_POSITION";
      return false;
   }

   int found = 0;
   for(int i = 0; i < OrdersTotal(); i++)
   {
      ulong t = OrderGetTicket(i);
      if(t == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) == cmd.symbol && OrderGetInteger(ORDER_MAGIC) == InpMagicNumber)
      {
         ticket_out = t;
         found++;
      }
   }
   if(found != 1 || ticket_out == 0)
   {
      reject_reason = "ACTIVE_PENDING_ORDER_NOT_UNIQUE";
      return false;
   }

   if(cmd.stop_loss <= 0 || cmd.take_profit <= 0)
   {
      reject_reason = "SL_AND_TP_MANDATORY";
      return false;
   }

   double ask = SymbolInfoDouble(cmd.symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(cmd.symbol, SYMBOL_BID);
   double point = SymbolInfoDouble(cmd.symbol, SYMBOL_POINT);
   long stops_pts = SymbolInfoInteger(cmd.symbol, SYMBOL_TRADE_STOPS_LEVEL);
   long freeze_pts = SymbolInfoInteger(cmd.symbol, SYMBOL_TRADE_FREEZE_LEVEL);
   double min_dist = MathMax(stops_pts, freeze_pts) * point;

   if(cmd.order_type == "BUY_LIMIT")
   {
      if(!(cmd.stop_loss < cmd.entry_price && cmd.entry_price < cmd.take_profit))
      {
         reject_reason = "INVALID_BUY_LIMIT_SL_TP_GEOMETRY";
         return false;
      }
      if(cmd.entry_price >= ask - min_dist)
      {
         reject_reason = "BUY_LIMIT_MODIFY_TOO_CLOSE_TO_ASK";
         return false;
      }
      if((cmd.entry_price - cmd.stop_loss) < min_dist || (cmd.take_profit - cmd.entry_price) < min_dist)
      {
         reject_reason = "SL_OR_TP_VIOLATES_BROKER_STOPS_LEVEL";
         return false;
      }
   }
   else if(cmd.order_type == "SELL_LIMIT")
   {
      if(!(cmd.take_profit < cmd.entry_price && cmd.entry_price < cmd.stop_loss))
      {
         reject_reason = "INVALID_SELL_LIMIT_SL_TP_GEOMETRY";
         return false;
      }
      if(cmd.entry_price <= bid + min_dist)
      {
         reject_reason = "SELL_LIMIT_MODIFY_TOO_CLOSE_TO_BID";
         return false;
      }
      if((cmd.stop_loss - cmd.entry_price) < min_dist || (cmd.entry_price - cmd.take_profit) < min_dist)
      {
         reject_reason = "SL_OR_TP_VIOLATES_BROKER_STOPS_LEVEL";
         return false;
      }
   }
   else
   {
      reject_reason = "INVALID_MODIFY_ORDER_TYPE";
      return false;
   }

   return true;
}

bool ValidateMarketOrderCommand(const DbsTradeCommand &cmd, string &reject_reason)
{
   reject_reason = "";

   // Safety gate: Market execution requires explicit opt-in in EA input parameters (OFF by default)
   if(!InpAllowMarketExecution)
   {
      reject_reason = "MARKET_EXECUTION_DISABLED_IN_EA_INPUTS";
      return false;
   }
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED))
   {
      reject_reason = "MT5_TERMINAL_TRADE_NOT_ALLOWED";
      return false;
   }
   if(cmd.symbol != InpSymbol)
   {
      reject_reason = "SYMBOL_MISMATCH_WITH_EA_INPUT";
      return false;
   }

   if(!SymbolSelect(cmd.symbol, true))
   {
      reject_reason = "SYMBOL_NOT_AVAILABLE";
      return false;
   }
   if(cmd.expires_at_utc > 0 && TimeTradeServer() >= cmd.expires_at_utc)
   {
      reject_reason = "COMMAND_EXPIRED";
      return false;
   }
   // Single Active Trade Cycle broker-side enforcement!
   if(CountDbsPendingOrders(cmd.symbol) > 0 || CountDbsOpenPositions(cmd.symbol) > 0)
   {
      reject_reason = "SINGLE_ACTIVE_CYCLE_VIOLATION_EXISTING_ORDER_OR_POSITION";
      return false;
   }

   bool is_buy = (cmd.order_type == "BUY_NOW");
   bool is_sell = (cmd.order_type == "SELL_NOW");
   if(!is_buy && !is_sell)
   {
      reject_reason = "INVALID_MARKET_ORDER_TYPE";
      return false;
   }

   // Volume validation WITHOUT silent rounding!
   double vol_min  = SymbolInfoDouble(cmd.symbol, SYMBOL_VOLUME_MIN);
   double vol_max  = SymbolInfoDouble(cmd.symbol, SYMBOL_VOLUME_MAX);
   double vol_step = SymbolInfoDouble(cmd.symbol, SYMBOL_VOLUME_STEP);
   if(vol_step <= 0 || cmd.volume < vol_min - 1e-9 || cmd.volume > vol_max + 1e-9)
   {
      reject_reason = "VOLUME_OUT_OF_BROKER_LIMITS";
      return false;
   }
   double steps = (cmd.volume - vol_min) / vol_step;
   if(MathAbs(steps - MathRound(steps)) > 1e-5)
   {
      reject_reason = "VOLUME_STEP_MISMATCH_NO_SILENT_ROUNDING";
      return false;
   }

   double ask = SymbolInfoDouble(cmd.symbol, SYMBOL_ASK);
   double bid = SymbolInfoDouble(cmd.symbol, SYMBOL_BID);
   double point = SymbolInfoDouble(cmd.symbol, SYMBOL_POINT);
   long stops_pts = SymbolInfoInteger(cmd.symbol, SYMBOL_TRADE_STOPS_LEVEL);
   double min_dist = stops_pts * point;

   if(ask <= 0 || bid <= 0 || point <= 0)
   {
      reject_reason = "INVALID_LIVE_BROKER_QUOTE";
      return false;
   }
   if(cmd.stop_loss <= 0 || cmd.take_profit <= 0)
   {
      reject_reason = "SL_AND_TP_MANDATORY";
      return false;
   }

   double live_price = is_buy ? ask : bid;
   int max_dev = (cmd.deviation_points > 0) ? cmd.deviation_points : 25;
   if(cmd.entry_price > 0)
   {
      double slip_pts = MathAbs(live_price - cmd.entry_price) / point;
      if(slip_pts > max_dev)
      {
         reject_reason = "MARKET_SLIPPAGE_TOLERANCE_EXCEEDED";
         return false;
      }
   }

   if(is_buy)
   {
      if(!(cmd.stop_loss < live_price && live_price < cmd.take_profit))
      {
         reject_reason = "INVALID_BUY_MARKET_SL_TP_GEOMETRY";
         return false;
      }
      if((live_price - cmd.stop_loss) < min_dist || (cmd.take_profit - live_price) < min_dist)
      {
         reject_reason = "SL_OR_TP_VIOLATES_BROKER_STOPS_LEVEL";
         return false;
      }
   }
   else
   {
      if(!(cmd.take_profit < live_price && live_price < cmd.stop_loss))
      {
         reject_reason = "INVALID_SELL_MARKET_SL_TP_GEOMETRY";
         return false;
      }
      if((cmd.stop_loss - live_price) < min_dist || (live_price - cmd.take_profit) < min_dist)
      {
         reject_reason = "SL_OR_TP_VIOLATES_BROKER_STOPS_LEVEL";
         return false;
      }
   }

   ENUM_ORDER_TYPE mql_mkt_type = is_buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double required_margin = 0.0;
   if(!OrderCalcMargin(mql_mkt_type, cmd.symbol, cmd.volume, live_price, required_margin))
   {
      reject_reason = "ORDER_CALC_MARGIN_FAILED";
      return false;
   }
   if(required_margin > AccountInfoDouble(ACCOUNT_MARGIN_FREE))
   {
      reject_reason = "INSUFFICIENT_FREE_MARGIN";
      return false;
   }

   return true;
}

#endif // __DBS_TRADE_BROKER_VALIDATOR_MQH__
