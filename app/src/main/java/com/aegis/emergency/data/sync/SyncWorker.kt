package com.aegis.emergency.data.sync

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/**
 * Persistent background cloud-sync worker managed by Android WorkManager.
 * Survives app minimization, screen lock, and swipe-away from recent apps.
 * Syncs both pending SOS envelopes AND refreshes active signed Admin Alerts.
 */
class SyncWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val client = BackendSyncClient(applicationContext)
        val outcome = client.syncPendingBatch(manualTrigger = false)
        if (client.hasActiveInternet()) {
            client.fetchAndStoreActiveAlerts()
        }
        return if (!outcome.backendReachable && outcome.hasRetryablePending && runAttemptCount < MAX_WORK_ATTEMPTS) {
            Result.retry()
        } else {
            Result.success()
        }
    }

    companion object {
        private const val WORK_NAME = "aegis_gateway_sync"
        const val INITIAL_BACKOFF_SECONDS = 30L
        const val MAX_WORK_ATTEMPTS = 5

        fun enqueueWhenOnline(context: Context, replaceExisting: Boolean = false) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build()
            val request = OneTimeWorkRequestBuilder<SyncWorker>()
                .setConstraints(constraints)
                .setBackoffCriteria(
                    BackoffPolicy.EXPONENTIAL,
                    INITIAL_BACKOFF_SECONDS,
                    TimeUnit.SECONDS,
                )
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                WORK_NAME,
                if (replaceExisting) ExistingWorkPolicy.REPLACE else ExistingWorkPolicy.KEEP,
                request,
            )
        }
    }
}
