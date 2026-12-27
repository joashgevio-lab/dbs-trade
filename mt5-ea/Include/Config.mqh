//+------------------------------------------------------------------+
//| Config.mqh — DBS TRADE Expert Advisor Input Configuration        |
//| SECURITY: NEVER store AI API keys or trading passwords in EA.    |
//+------------------------------------------------------------------+
#ifndef __DBS_TRADE_CONFIG_MQH__
#define __DBS_TRADE_CONFIG_MQH__

input string   InpBackendBaseUrl       = "https://api.dbstrade.local/api/v1"; // Backend HTTPS Base URL
input string   InpClientId             = "";                                   // Rotatable EA Client ID
input string   InpClientSecret         = "";                                   // Rotatable EA HMAC Secret (enter in terminal only)
input string   InpSymbol               = "XAUUSD";                             // Target Trading Symbol
input long     InpMagicNumber          = 260501;                               // DBS TRADE Magic Number
input int      InpHeartbeatSec         = 10;                                   // Heartbeat Interval (seconds)
input int      InpCommandPollSec       = 3;                                    // Command Poll Interval (seconds)
input int      InpReconcileSec         = 20;                                   // Reconciliation Interval (seconds)
input int      InpHttpTimeoutMs        = 5000;                                 // HTTP WebRequest Timeout (ms)
input int      InpMaxRetryBackoffSec   = 60;                                   // Max Reconnect Backoff (seconds)
input string   InpVpsHostname          = "VPS-WIN-MT5-01";                     // VPS Identifier Label
input bool     InpAllowMarketExecution = false;                                // v2.0.2 Opt-In Market Execution (BUY_NOW/SELL_NOW) - OFF by default

#define DBS_EA_VERSION                 "2.0.2"
#define DBS_STATE_FILE                 "DBS_TRADE_state.dat"

#endif // __DBS_TRADE_CONFIG_MQH__
