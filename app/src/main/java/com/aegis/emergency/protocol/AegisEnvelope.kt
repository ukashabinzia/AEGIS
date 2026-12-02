package com.aegis.emergency.protocol

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.UUID

/**
 * Shared AEGIS-DTN-1.0 message protocol compatible with the Django `/api/v1/sync/batch/`
 * backend and the public AEGIS Network Lab simulator.
 */
data class AegisEnvelope(
    val messageId: String,
    val originDeviceId: String,
    val messageType: String = "SOS_REPORT",
    val priority: String = "CRITICAL",
    val createdAtUtc: String,
    val expiresAtUtc: String,
    val hopCount: Int = 0,
    val ttlHops: Int = 5,
    val hopTrace: List<String>,
    val incidentType: String,
    val description: String,
    val latitude: Double,
    val longitude: Double,
) {
    fun isExpired(now: Instant = Instant.now()): Boolean {
        return try {
            Instant.parse(expiresAtUtc).isBefore(now)
        } catch (_: Exception) {
            false
        }
    }

    fun canForwardTo(peerDeviceId: String): Boolean {
        return !isExpired() && hopCount < ttlHops && !hopTrace.contains(peerDeviceId)
    }

    fun withRelayHop(relayDeviceId: String): AegisEnvelope {
        val nextTrace = if (hopTrace.contains(relayDeviceId)) hopTrace else hopTrace + relayDeviceId
        return copy(hopCount = hopCount + 1, hopTrace = nextTrace)
    }

    /** Serialize for Nearby Connections peer-to-peer byte transfer. */
    fun toWireJson(): String {
        val traceArr = JSONArray()
        hopTrace.forEach { traceArr.put(it) }
        val payload = JSONObject().apply {
            put("incident_type", incidentType)
            put("description", description)
            put("latitude", latitude)
            put("longitude", longitude)
            put("reported_urgency", priority)
            put("reporter_identifier", originDeviceId)
            put("reported_at", createdAtUtc)
        }
        return JSONObject().apply {
            put("frame_type", "ENVELOPE")
            put("protocol", PROTOCOL_VERSION)
            put("message_id", messageId)
            put("origin_device_id", originDeviceId)
            put("message_type", messageType)
            put("priority", priority)
            put("created_at_utc", createdAtUtc)
            put("expires_at_utc", expiresAtUtc)
            put("hop_count", hopCount)
            put("ttl_hops", ttlHops)
            put("hop_trace", traceArr)
            put("payload", payload)
        }.toString()
    }

    /** Serialize into exact Django POST /api/v1/sync/batch/ message item. */
    fun toBackendSyncMessage(carrierDeviceId: String): JSONObject {
        val payload = JSONObject().apply {
            put("incident_type", incidentType)
            put("description", description)
            put("latitude", latitude)
            put("longitude", longitude)
            put("reported_urgency", priority)
            put("reporter_identifier", originDeviceId)
            put("reported_at", createdAtUtc)
        }
        return JSONObject().apply {
            put("message_id", messageId)
            put("message_type", messageType)
            put("sender_device_id", carrierDeviceId)
            put("payload", payload)
        }
    }

    companion object {
        const val PROTOCOL_VERSION = "AEGIS-DTN-1.0"

        fun createNewSos(
            originDeviceId: String,
            incidentType: String,
            description: String,
            latitude: Double,
            longitude: Double,
            priority: String = "CRITICAL",
            ttlHops: Int = 5,
            expiryHours: Long = 72,
        ): AegisEnvelope {
            val now = Instant.now()
            return AegisEnvelope(
                messageId = UUID.randomUUID().toString(),
                originDeviceId = originDeviceId,
                messageType = "SOS_REPORT",
                priority = priority,
                createdAtUtc = now.toString(),
                expiresAtUtc = now.plus(expiryHours, ChronoUnit.HOURS).toString(),
                hopCount = 0,
                ttlHops = ttlHops,
                hopTrace = listOf(originDeviceId),
                incidentType = incidentType,
                description = description,
                latitude = latitude,
                longitude = longitude,
            )
        }

        fun buildRelayAckJson(messageId: String, receiverDeviceId: String): String {
            return JSONObject().apply {
                put("frame_type", "RELAY_ACK")
                put("protocol", PROTOCOL_VERSION)
                put("message_id", messageId)
                put("receiver_device_id", receiverDeviceId)
                put("acked_at_utc", Instant.now().toString())
            }.toString()
        }

        fun fromWireJson(raw: String): AegisEnvelope? {
            return try {
                val obj = JSONObject(raw)
                if (obj.optString("frame_type") != "ENVELOPE") return null
                val payload = obj.getJSONObject("payload")
                val traceArr = obj.optJSONArray("hop_trace") ?: JSONArray()
                val trace = buildList {
                    for (i in 0 until traceArr.length()) {
                        add(traceArr.getString(i))
                    }
                }
                AegisEnvelope(
                    messageId = obj.getString("message_id"),
                    originDeviceId = obj.getString("origin_device_id"),
                    messageType = obj.optString("message_type", "SOS_REPORT"),
                    priority = obj.optString("priority", "CRITICAL"),
                    createdAtUtc = obj.getString("created_at_utc"),
                    expiresAtUtc = obj.getString("expires_at_utc"),
                    hopCount = obj.optInt("hop_count", 0),
                    ttlHops = obj.optInt("ttl_hops", 5),
                    hopTrace = trace,
                    incidentType = payload.optString("incident_type", "OTHER"),
                    description = payload.optString("description", "Emergency SOS"),
                    latitude = payload.getDouble("latitude"),
                    longitude = payload.getDouble("longitude"),
                )
            } catch (_: Exception) {
                null
            }
        }
    }
}
