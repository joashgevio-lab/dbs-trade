//+------------------------------------------------------------------+
//| CryptoHMAC.mqh — SHA-256 & HMAC-SHA256 Signing for DBS TRADE EA  |
//| Uses MQL5 native CryptEncode(CRYPT_HASH_SHA256)                  |
//+------------------------------------------------------------------+
#ifndef __DBS_TRADE_CRYPTO_HMAC_MQH__
#define __DBS_TRADE_CRYPTO_HMAC_MQH__

string BytesToHexLower(const uchar &data[])
{
   string hex = "";
   int n = ArraySize(data);
   for(int i = 0; i < n; i++)
      hex += StringFormat("%02x", data[i]);
   return hex;
}

string Sha256Hex(const string payload)
{
   // MQL5 CryptEncode(CRYPT_HASH_SHA256) returns 0 on a 0-length uchar[] array (e.g. GET requests).
   if(StringLen(payload) == 0)
      return "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";
   uchar src[];
   int len = StringToCharArray(payload, src, 0, WHOLE_ARRAY, CP_UTF8);
   if(len > 0)
      ArrayResize(src, len - 1); // strip trailing null byte
   uchar empty_key[];
   uchar hash[];
   if(CryptEncode(CRYPT_HASH_SHA256, src, empty_key, hash) <= 0)
      return "";
   return BytesToHexLower(hash);
}

string HmacSha256Hex(const string secret, const string message)
{
   uchar key_bytes[];
   int klen = StringToCharArray(secret, key_bytes, 0, WHOLE_ARRAY, CP_UTF8);
   if(klen > 0)
      ArrayResize(key_bytes, klen - 1);

   // RFC 2104 block size = 64 bytes for SHA-256
   uchar block_key[64];
   ArrayInitialize(block_key, 0);
   if(ArraySize(key_bytes) > 64)
   {
      uchar empty[];
      uchar hashed_key[];
      CryptEncode(CRYPT_HASH_SHA256, key_bytes, empty, hashed_key);
      ArrayCopy(block_key, hashed_key, 0, 0, MathMin(ArraySize(hashed_key), 64));
   }
   else
   {
      ArrayCopy(block_key, key_bytes, 0, 0, ArraySize(key_bytes));
   }

   uchar ipad[64], opad[64];
   for(int i = 0; i < 64; i++)
   {
      ipad[i] = (uchar)(block_key[i] ^ 0x36);
      opad[i] = (uchar)(block_key[i] ^ 0x5c);
   }

   uchar msg_bytes[];
   int mlen = StringToCharArray(message, msg_bytes, 0, WHOLE_ARRAY, CP_UTF8);
   if(mlen > 0)
      ArrayResize(msg_bytes, mlen - 1);

   uchar inner_buf[];
   ArrayResize(inner_buf, 64 + ArraySize(msg_bytes));
   ArrayCopy(inner_buf, ipad, 0, 0, 64);
   if(ArraySize(msg_bytes) > 0)
      ArrayCopy(inner_buf, msg_bytes, 64, 0, ArraySize(msg_bytes));

   uchar empty_k[], inner_hash[];
   if(CryptEncode(CRYPT_HASH_SHA256, inner_buf, empty_k, inner_hash) <= 0)
      return "";

   uchar outer_buf[];
   ArrayResize(outer_buf, 64 + ArraySize(inner_hash));
   ArrayCopy(outer_buf, opad, 0, 0, 64);
   ArrayCopy(outer_buf, inner_hash, 64, 0, ArraySize(inner_hash));

   uchar final_hash[];
   if(CryptEncode(CRYPT_HASH_SHA256, outer_buf, empty_k, final_hash) <= 0)
      return "";

   return BytesToHexLower(final_hash);
}

string GenerateNonce()
{
   return StringFormat("%I64u-%d-%d", (ulong)GetMicrosecondCount(), MathRand(), MathRand());
}

string BuildDbsSignature(
   const string secret,
   const string method,
   const string path,
   const string timestamp_str,
   const string nonce,
   const string body
)
{
   string body_hash = Sha256Hex(body);
   string canonical = method + "\n" + path + "\n" + timestamp_str + "\n" + nonce + "\n" + body_hash;
   return HmacSha256Hex(secret, canonical);
}

#endif // __DBS_TRADE_CRYPTO_HMAC_MQH__
