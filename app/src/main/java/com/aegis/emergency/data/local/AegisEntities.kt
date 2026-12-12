package com.aegis.emergency.data.local

import androidx.room.Entity
import androidx.room.PrimaryKey

object DeliveryStatus {
    const val SAVED_LOCAL = "SAVED_LOCAL"
    const val SEARCHING_FOR_PEERS = "SEARCHING_FOR_PEERS"
    const val PEER_RECEIVED = "PEER_RECEIVED"
    const val ACK_RECEIVED = "ACK_RECEIVED"
    const val QUEUED_FOR_CLOUD = "QUEUED_FOR_CLOUD"
    const val SYNCING_SERVER = "SYNCING_SERVER"
    const val RETRY_PENDING = "RETRY_PENDING"
    const val SYNCED_SERVER = "SYNCED_SERVER"
    const val DELIVERY_FAILED = "DELIVERY_FAILED"
    const val EXPIRED = "EXPIRED"
}

object AlertDeliveryStatus {
    const val ALERT_RECEIVED_SERVER = "ALERT_RECEIVED_SERVER"
    const val ALERT_STORED_LOCAL = "ALERT_STORED_LOCAL"
    const val ALERT_PEER_RECEIVED = "ALERT_PEER_RECEIVED"
    const val ALERT_ACK_RECEIVED = "ALERT_ACK_RECEIVED"
    const val ALERT_FORWARDED = "ALERT_FORWARDED"
    const val ALERT_EXPIRED = "ALERT_EXPIRED"
}

@Entity(tableName = "outbox_messages")
data class OutboxMessageEntity(
    @PrimaryKey val messageId: String,
    val originDeviceId: String,
    val incidentType: String,
    val description: String,
    val latitude: Double,
    val longitude: Double,
    val priority: String,
    val hopCount: Int,
    val ttlHops: Int,
    val hopTraceCsv: String,
    val createdAtUtc: String,
    val expiresAtUtc: String,
    val deliveryStatus: String,
    val retryCount: Int = 0,
    val lastError: String? = null,
    val linkedIncidentId: String? = null,
    val updatedAtEpochMs: Long = System.currentTimeMillis(),
    val peerAckReceived: Boolean = false,
    val peerAckFromDeviceId: String? = null,
    val lastAttemptEpochMs: Long? = null,
    val nextRetryEpochMs: Long? = null,
    val serverAcceptedAtUtc: String? = null,
    val messageType: String = "SOS_REPORT",
    val isSos: Boolean = true,
    val encryptedEnvelopeJson: String? = null,
)

@Entity(tableName = "seen_messages")
data class SeenMessageEntity(
    @PrimaryKey val messageId: String,
    val serverAcked: Boolean = false,
    val firstSeenEpochMs: Long = System.currentTimeMillis(),
)

@Entity(tableName = "alerts")
data class AlertEntity(
    @PrimaryKey val alertId: String,
    val title: String,
    val description: String,
    val hazardType: String,
    val severity: String,
    val recordClassification: String,
    val affectedArea: String,
    val regionCode: String,
    val sourceName: String,
    val effectiveFromUtc: String,
    val effectiveUntilUtc: String,
    val hopCount: Int = 0,
    val ttlHops: Int = 5,
    val hopTraceCsv: String = "",
    val signatureHmac: String = "",
    val signatureEcdsa: String = "",
    val cryptographicallyVerified: Boolean = false,
    val deliveryStatus: String = AlertDeliveryStatus.ALERT_STORED_LOCAL,
    val sourceChannel: String = "SERVER",
    val peerAckCount: Int = 0,
    val receivedAtEpochMs: Long = System.currentTimeMillis(),
)

/** Cached copy of the authenticated citizen's own server-tracked incident reports. */
@Entity(tableName = "citizen_reports")
data class CitizenReportEntity(
    @PrimaryKey val incidentId: String,
    val incidentType: String,
    val description: String,
    val latitude: Double,
    val longitude: Double,
    val severity: String,
    val priorityScore: Int,
    val serverStatus: String,
    val source: String,
    val assignedTeamSummary: String = "",
    val isSos: Boolean = false,
    val createdAtUtc: String,
    val syncedAtEpochMs: Long = System.currentTimeMillis(),
)
