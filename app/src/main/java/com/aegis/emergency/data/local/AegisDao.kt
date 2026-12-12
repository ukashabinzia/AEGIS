package com.aegis.emergency.data.local

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Dao
interface AegisDao {
    @Query("SELECT * FROM outbox_messages ORDER BY updatedAtEpochMs DESC")
    fun observeOutbox(): Flow<List<OutboxMessageEntity>>

    @Query(
        "SELECT * FROM outbox_messages " +
            "WHERE deliveryStatus NOT IN ('SYNCED_SERVER', 'EXPIRED', 'SYNCING_SERVER') " +
            "ORDER BY updatedAtEpochMs ASC"
    )
    suspend fun getPendingForCloudSync(): List<OutboxMessageEntity>

    @Query(
        "UPDATE outbox_messages SET deliveryStatus = 'QUEUED_FOR_CLOUD', updatedAtEpochMs = :updatedAt " +
            "WHERE deliveryStatus = 'SYNCING_SERVER'"
    )
    suspend fun recoverInterruptedSyncing(updatedAt: Long = System.currentTimeMillis()): Int

    @Query(
        "SELECT * FROM outbox_messages " +
            "WHERE deliveryStatus IN ('SAVED_LOCAL', 'SEARCHING_FOR_PEERS', 'PEER_RECEIVED', 'QUEUED_FOR_CLOUD', 'RETRY_PENDING') " +
            "ORDER BY updatedAtEpochMs ASC"
    )
    suspend fun getEligibleForPeerRelay(): List<OutboxMessageEntity>

    @Query("SELECT * FROM outbox_messages WHERE messageId = :messageId LIMIT 1")
    suspend fun getMessageById(messageId: String): OutboxMessageEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertOutbox(entity: OutboxMessageEntity)

    @Query(
        "UPDATE outbox_messages SET " +
            "deliveryStatus = :status, " +
            "linkedIncidentId = COALESCE(:incidentId, linkedIncidentId), " +
            "lastError = :error, " +
            "serverAcceptedAtUtc = COALESCE(:serverAcceptedAtUtc, serverAcceptedAtUtc), " +
            "nextRetryEpochMs = :nextRetryEpochMs, " +
            "updatedAtEpochMs = :updatedAt " +
            "WHERE messageId = :messageId"
    )
    suspend fun updateDeliveryStatus(
        messageId: String,
        status: String,
        incidentId: String? = null,
        error: String? = null,
        serverAcceptedAtUtc: String? = null,
        nextRetryEpochMs: Long? = null,
        updatedAt: Long = System.currentTimeMillis(),
    )

    @Query(
        "UPDATE outbox_messages SET " +
            "peerAckReceived = 1, " +
            "peerAckFromDeviceId = :peerDeviceId, " +
            "deliveryStatus = CASE WHEN deliveryStatus = 'SYNCED_SERVER' THEN 'SYNCED_SERVER' ELSE 'ACK_RECEIVED' END, " +
            "lastError = NULL, " +
            "nextRetryEpochMs = NULL, " +
            "updatedAtEpochMs = :updatedAt " +
            "WHERE messageId = :messageId"
    )
    suspend fun markPeerAckReceived(
        messageId: String,
        peerDeviceId: String,
        updatedAt: Long = System.currentTimeMillis(),
    )

    @Query(
        "UPDATE outbox_messages SET " +
            "lastAttemptEpochMs = :attemptAt, " +
            "updatedAtEpochMs = :attemptAt " +
            "WHERE messageId = :messageId"
    )
    suspend fun recordAttempt(
        messageId: String,
        attemptAt: Long = System.currentTimeMillis(),
    )

    @Query(
        "UPDATE outbox_messages SET " +
            "retryCount = retryCount + 1, " +
            "deliveryStatus = :status, " +
            "lastError = :error, " +
            "lastAttemptEpochMs = :attemptAt, " +
            "nextRetryEpochMs = :nextRetryEpochMs, " +
            "updatedAtEpochMs = :attemptAt " +
            "WHERE messageId = :messageId"
    )
    suspend fun recordRetryFailure(
        messageId: String,
        status: String,
        error: String?,
        nextRetryEpochMs: Long?,
        attemptAt: Long = System.currentTimeMillis(),
    )

    @Query(
        "UPDATE outbox_messages SET " +
            "deliveryStatus = 'QUEUED_FOR_CLOUD', " +
            "nextRetryEpochMs = NULL, " +
            "updatedAtEpochMs = :updatedAt " +
            "WHERE deliveryStatus = 'DELIVERY_FAILED'"
    )
    suspend fun rearmFailedForCloudRetry(updatedAt: Long = System.currentTimeMillis()): Int

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun markSeen(seen: SeenMessageEntity)

    @Query("SELECT EXISTS(SELECT 1 FROM seen_messages WHERE messageId = :messageId)")
    suspend fun hasSeen(messageId: String): Boolean

    @Query("SELECT deliveryStatus FROM outbox_messages WHERE messageId = :messageId LIMIT 1")
    suspend fun getDeliveryStatus(messageId: String): String?

    @Query("UPDATE seen_messages SET serverAcked = 1 WHERE messageId = :messageId")
    suspend fun markServerAcked(messageId: String)

    // --- Admin-Issued Alerts (Online + Offline Store-and-Forward) ---
    @Query("SELECT * FROM alerts ORDER BY receivedAtEpochMs DESC")
    fun observeAlerts(): Flow<List<AlertEntity>>

    @Query("SELECT * FROM alerts WHERE deliveryStatus != 'ALERT_EXPIRED' ORDER BY receivedAtEpochMs DESC")
    suspend fun getActiveAlertsForRelay(): List<AlertEntity>

    @Query("SELECT EXISTS(SELECT 1 FROM alerts WHERE alertId = :alertId)")
    suspend fun hasAlert(alertId: String): Boolean

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAlert(alert: AlertEntity)

    @Query("UPDATE alerts SET deliveryStatus = :status WHERE alertId = :alertId")
    suspend fun updateAlertStatus(alertId: String, status: String)

    @Query("UPDATE alerts SET peerAckCount = peerAckCount + 1, deliveryStatus = 'ALERT_ACK_RECEIVED' WHERE alertId = :alertId")
    suspend fun incrementAlertPeerAck(alertId: String)

    // --- Authenticated Citizen's Own Server Reports (Cached for Offline Viewing) ---
    @Query("SELECT * FROM citizen_reports ORDER BY createdAtUtc DESC")
    fun observeCitizenReports(): Flow<List<CitizenReportEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertCitizenReports(reports: List<CitizenReportEntity>)

    @Query("DELETE FROM citizen_reports")
    suspend fun clearCitizenReports()
}
