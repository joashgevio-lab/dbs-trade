package com.dbstrade.app

import android.app.Application
import com.dbstrade.app.core.storage.NonTradingSyncWorker

class DbsTradeApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        // Schedule non-trading periodic dashboard/alert sync via WorkManager
        NonTradingSyncWorker.schedule(this)
    }
}
