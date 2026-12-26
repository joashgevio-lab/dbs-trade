//+------------------------------------------------------------------+
//| StateStore.mqh — Persistent Executed Command IDs (Idempotency)   |
//| Survives VPS / MT5 terminal restart to prevent duplicate orders. |
//+------------------------------------------------------------------+
#ifndef __DBS_TRADE_STATE_STORE_MQH__
#define __DBS_TRADE_STATE_STORE_MQH__

#include "Config.mqh"

class CDbsStateStore
{
private:
   string m_executed_ids[];

   void SaveToDisk()
   {
      int handle = FileOpen(DBS_STATE_FILE, FILE_WRITE | FILE_TXT | FILE_ANSI);
      if(handle == INVALID_HANDLE) return;
      int total = ArraySize(m_executed_ids);
      // Keep last 500 command IDs
      int start = MathMax(0, total - 500);
      for(int i = start; i < total; i++)
         FileWriteString(handle, m_executed_ids[i] + "\n");
      FileClose(handle);
   }

public:
   void LoadFromDisk()
   {
      ArrayResize(m_executed_ids, 0);
      if(!FileIsExist(DBS_STATE_FILE)) return;
      int handle = FileOpen(DBS_STATE_FILE, FILE_READ | FILE_TXT | FILE_ANSI);
      if(handle == INVALID_HANDLE) return;
      while(!FileIsEnding(handle))
      {
         string line = FileReadString(handle);
         StringTrimLeft(line);
         StringTrimRight(line);
         if(StringLen(line) > 0)
         {
            int n = ArraySize(m_executed_ids);
            ArrayResize(m_executed_ids, n + 1);
            m_executed_ids[n] = line;
         }
      }
      FileClose(handle);
   }

   bool HasExecuted(const string command_id) const
   {
      int total = ArraySize(m_executed_ids);
      for(int i = 0; i < total; i++)
      {
         if(m_executed_ids[i] == command_id)
            return true;
      }
      return false;
   }

   void MarkExecuted(const string command_id)
   {
      if(HasExecuted(command_id)) return;
      int n = ArraySize(m_executed_ids);
      ArrayResize(m_executed_ids, n + 1);
      m_executed_ids[n] = command_id;
      SaveToDisk();
   }
};

#endif // __DBS_TRADE_STATE_STORE_MQH__
