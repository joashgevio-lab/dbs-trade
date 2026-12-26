package com.dbstrade.app.core.storage

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.dbstrade.app.core.network.NetworkClient
import com.dbstrade.app.core.security.SecureTokenStore
import java.util.concurrent.TimeUnit

/**
 * WorkManager non-trading background sync worker.
 * Strictly read-only dashboard & alert sync; NEVER sends trading orders.
 */
class NonTradingSyncWorker(
    appContext: Context,
    params: WorkerParameters
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val tokenStore = SecureTokenStore(applicationContext)
        if (!tokenStore.isLoggedIn()) return Result.success()
        val cache = LocalCacheStore(applicationContext)
        return try {
            val api = NetworkClient.buildApi(tokenStore)
            val dashboard = api.getDashboard()
            cache.saveDashboard(dashboard)
            Result.success()
        } catch (_: Exception) {
            Result.retry()
        }
    }

    companion object {
        fun schedule(context: Context) {
            val req = PeriodicWorkRequestBuilder<NonTradingSyncWorker>(15, TimeUnit.MINUTES).build()
            WorkManager.getInstance(context).enqueue(req)
        }
    }
}
