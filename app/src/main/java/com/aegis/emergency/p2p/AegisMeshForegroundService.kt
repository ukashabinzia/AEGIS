package com.aegis.emergency.p2p

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.aegis.emergency.MainActivity
import com.aegis.emergency.data.sync.AegisPreferences
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/**
 * Android-compliant Foreground Service (type: connectedDevice) that keeps Google Nearby
 * Connections P2P advertising, discovery, and bounded retry loops active while the app
 * is minimized or the screen is locked.
 *
 * Uses START_NOT_STICKY so if the user explicitly stops the radio or swipes the app away,
 * Android's lifecycle is respected; all queued SOS messages remain safely persisted in Room
 * and WorkManager continues cloud-sync retries when internet returns.
 */
class AegisMeshForegroundService : Service() {

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            AegisPreferences.setAutoMeshEnabled(applicationContext, false)
            NearbyRelayManager.getInstance(applicationContext).stopMeshRadio()
            _serviceRunning.value = false
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return START_NOT_STICKY
        }

        AegisPreferences.setAutoMeshEnabled(applicationContext, true)
        val notification = buildNotification(
            "AEGIS Emergency Relay Active",
            "Automatically guarding offline SOS & alert delivery.",
        )

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE,
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }

        _serviceRunning.value = true
        NearbyRelayManager.getInstance(applicationContext).startMeshRadio()
        return START_STICKY
    }

    override fun onDestroy() {
        _serviceRunning.value = false
        NearbyRelayManager.getInstance(applicationContext).stopMeshRadio()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun createNotificationChannel() {
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            CHANNEL_ID,
            "AEGIS Offline P2P Mesh",
            NotificationManager.IMPORTANCE_LOW,
        ).apply {
            description = "Keeps Nearby Connections SOS peer discovery active when minimized or locked."
        }
        manager.createNotificationChannel(channel)
    }

    private fun buildNotification(title: String, body: String): Notification {
        val openIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            openIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle(title)
            .setContentText(body)
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setOngoing(true)
            .setContentIntent(pendingIntent)
            .build()
    }

    companion object {
        private const val CHANNEL_ID = "aegis_mesh_channel"
        private const val NOTIFICATION_ID = 4109
        const val ACTION_START = "com.aegis.emergency.action.START_MESH"
        const val ACTION_STOP = "com.aegis.emergency.action.STOP_MESH"

        private val _serviceRunning = MutableStateFlow(false)
        val serviceRunning: StateFlow<Boolean> = _serviceRunning

        fun start(context: Context) {
            val intent = Intent(context, AegisMeshForegroundService::class.java).apply {
                action = ACTION_START
            }
            ContextCompat.startForegroundService(context, intent)
        }

        fun stop(context: Context) {
            val intent = Intent(context, AegisMeshForegroundService::class.java).apply {
                action = ACTION_STOP
            }
            context.startService(intent)
        }
    }
}
