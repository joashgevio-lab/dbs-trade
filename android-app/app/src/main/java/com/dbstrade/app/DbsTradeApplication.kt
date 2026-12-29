package com.dbstrade.app

import android.app.Application
import androidx.work.WorkManager

class DbsTradeApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        // SEC-010: Cancel all legacy NonTradingSyncWorker jobs (previously enqueued non-uniquely on every launch)
        WorkManager.getInstance(this).cancelAllWork()
    }
}
