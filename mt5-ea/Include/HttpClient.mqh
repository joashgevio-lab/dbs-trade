//+------------------------------------------------------------------+
//| HttpClient.mqh — Signed HTTPS Client with Exponential Backoff    |
//+------------------------------------------------------------------+
#ifndef __DBS_TRADE_HTTP_CLIENT_MQH__
#define __DBS_TRADE_HTTP_CLIENT_MQH__

#include "Config.mqh"
#include "CryptoHMAC.mqh"

class CDbsHttpClient
{
private:
   int      m_consecutive_failures;
   datetime m_next_allowed_call;

   string ExtractPathFromUrl(const string full_url)
   {
      int idx = StringFind(full_url, "://");
      if(idx < 0) return "/";
      int slash = StringFind(full_url, "/", idx + 3);
      if(slash < 0) return "/";
      int q = StringFind(full_url, "?", slash);
      if(q > 0) return StringSubstr(full_url, slash, q - slash);
      return StringSubstr(full_url, slash);
   }

public:
   CDbsHttpClient() : m_consecutive_failures(0), m_next_allowed_call(0) {}

   bool IsBackoffActive() const
   {
      return (TimeGMT() < m_next_allowed_call);
   }

   int Request(
      const string method,
      const string endpoint,
      const string body_json,
      string &response_out
   )
   {
      response_out = "";
      if(StringLen(InpClientId) == 0 || StringLen(InpClientSecret) == 0)
      {
         Print("[DBS TRADE] Missing InpClientId or InpClientSecret. Refusing unsigned request.");
         return -1;
      }

      string url = InpBackendBaseUrl + endpoint;
      // DBS-SEC-018 / SEC-018: Refuse cleartext HTTP for remote backends; prevent http://localhost.evil.com prefix bypass
      bool is_https = (StringFind(url, "https://") == 0);
      bool is_local_http = (
         url == "http://127.0.0.1"
         || StringFind(url, "http://127.0.0.1/") == 0
         || StringFind(url, "http://127.0.0.1:") == 0
         || url == "http://localhost"
         || StringFind(url, "http://localhost/") == 0
         || StringFind(url, "http://localhost:") == 0
      );
      if(!is_https && !is_local_http)
      {
         Print("[DBS TRADE] Refusing non-HTTPS backend URL: ", url);
         return -1;
      }
      string path = ExtractPathFromUrl(url);
      string ts_str = IntegerToString((long)TimeGMT());
      string nonce = GenerateNonce();
      string sig = BuildDbsSignature(InpClientSecret, method, path, ts_str, nonce, body_json);

      string headers =
         "Content-Type: application/json\r\n" +
         "X-DBS-Client-Id: " + InpClientId + "\r\n" +
         "X-DBS-Timestamp: " + ts_str + "\r\n" +
         "X-DBS-Nonce: " + nonce + "\r\n" +
         "X-DBS-Signature: " + sig + "\r\n";

      uchar post_data[];
      if(StringLen(body_json) > 0)
      {
         int len = StringToCharArray(body_json, post_data, 0, WHOLE_ARRAY, CP_UTF8);
         if(len > 0) ArrayResize(post_data, len - 1);
      }

      uchar result_data[];
      string result_headers = "";
      ResetLastError();
      int http_code = WebRequest(method, url, headers, InpHttpTimeoutMs, post_data, result_data, result_headers);

      if(http_code == -1)
      {
         int err = GetLastError();
         m_consecutive_failures++;
         int delay = (int)MathMin((double)InpMaxRetryBackoffSec, MathPow(2.0, MathMin(m_consecutive_failures, 6)));
         m_next_allowed_call = TimeGMT() + delay;
         PrintFormat("[DBS TRADE] WebRequest failed (err=%d). Backoff %ds. Ensure URL is whitelisted in MT5.", err, delay);
         return -1;
      }

      response_out = CharArrayToString(result_data, 0, WHOLE_ARRAY, CP_UTF8);
      if(http_code >= 200 && http_code < 300)
      {
         m_consecutive_failures = 0;
         m_next_allowed_call = 0;
      }
      else if(http_code == 429 || http_code >= 500)
      {
         m_consecutive_failures++;
         int delay = (int)MathMin((double)InpMaxRetryBackoffSec, MathPow(2.0, MathMin(m_consecutive_failures, 6)));
         m_next_allowed_call = TimeGMT() + delay;
         PrintFormat("[DBS TRADE] Backend returned HTTP %d. Applying %ds exponential backoff.", http_code, delay);
      }
      return http_code;
   }
};

#endif // __DBS_TRADE_HTTP_CLIENT_MQH__
