package com.aegis.emergency.notifications

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.aegis.emergency.MainActivity
import java.util.Collections

/**
 * Generates visible Android system notifications when a new valid emergency alert
 * arrives via HTTPS or offline Nearby Connections.
 *
 * - Deduplicates by alertId so repeated fetches/relays never spam notifications.
 * - Checks POST_NOTIFICATIONS permission on Android 13+; if denied, exits cleanly
 *   while the alert remains safely persisted in Room.
 * - Tapping the notification opens MainActivity directly on the Alerts screen.
 */
object AlertNotificationHelper {
    const val CHANNEL_ID = "aegis_emergency_alerts"
    const val EXTRA_OPEN_ALERTS = "com.aegis.emergency.OPEN_ALERTS"
    const val EXTRA_ALERT_ID = "com.aegis.emergency.ALERT_ID"

    private val notifiedIds: MutableSet<String> = Collections.synchronizedSet(mutableSetOf())

    /** Pure deduplication helper (unit-testable on JVM). */
    fun shouldNotify(alertId: String, alreadyStoredInRoom: Boolean, isExpired: Boolean): Boolean {
        if (alertId.isBlank() || alreadyStoredInRoom || isExpired) return false
        return notifiedIds.add(alertId)
    }

    internal fun clearSessionCacheForTests() {
        notifiedIds.clear()
    }

    fun ensureChannel(context: Context) {
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            CHANNEL_ID,
            "AEGIS Emergency Alerts",
            NotificationManager.IMPORTANCE_HIGH,
        ).apply {
            description = "Critical emergency warnings received online or via offline Nearby Connections."
            enableVibration(true)
        }
        manager.createNotificationChannel(channel)
    }

    fun notifyNewAlert(
        context: Context,
        alertId: String,
        title: String,
        severity: String,
        description: String,
        viaNearbyPeer: Boolean,
        alreadyStoredInRoom: Boolean = false,
        isExpired: Boolean = false,
    ) {
        if (!shouldNotify(alertId, alreadyStoredInRoom, isExpired)) return

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS,
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) return
        }

        ensureChannel(context)

        val openIntent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(EXTRA_OPEN_ALERTS, true)
            putExtra(EXTRA_ALERT_ID, alertId)
        }
        val notificationId = alertId.hashCode()
        val pendingIntent = PendingIntent.getActivity(
            context,
            notificationId,
            openIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )

        val channelSuffix = if (viaNearbyPeer) " (via Nearby Peer)" else ""
        val contentTitle = "[$severity] $title"
        val shortBody = description.take(180) + channelSuffix

        val notification = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_alert)
            .setContentTitle(contentTitle)
            .setContentText(shortBody)
            .setStyle(NotificationCompat.BigTextStyle().bigText("$description$channelSuffix"))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(pendingIntent)
            .build()

        try {
            NotificationManagerCompat.from(context).notify(notificationId, notification)
        } catch (_: SecurityException) {
            // Permission revoked at runtime; alert remains persisted in Room
        }
    }
}
