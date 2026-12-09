package com.aegis.emergency.protocol

import com.aegis.emergency.crypto.E2EEncryptionEngine
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.UUID

/**
 * Shared AEGIS-DTN-1.0 / AEGIS-E2E-2.0 message envelope.
 *
 * When `encryptedEnvelopeJson` is populated (AEGIS-E2E-2.0):
 * - Intermediate P2P relay phones NEVER receive plaintext emergency descriptions or GPS.
 * - Original sender identity & payload hash remain immutable and ECDSA-signed.
 * - Intermediate relays append signed metadata to `relay_hops` without altering the signed original.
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
    val isSos: Boolean = messageType == "SOS_REPORT",
    val encryptedEnvelopeJson: String? = null,
) {
    val isE2EEncrypted: Boolean
        get() = !encryptedEnvelopeJson.isNullOrBlank()

    fun isExpired(now: Instant = Instant.now()): Boolean {
        return try {
            Instant.parse(expiresAtUtc).isBefore(now)
        } catch (_: Exception) {
            true
        }
    }

    fun canForwardTo(peerDeviceId: String): Boolean {
        return !isExpired() && hopCount < ttlHops && !hopTrace.contains(peerDeviceId)
    }

    fun withRelayHop(
        relayDeviceId: String,
        previousHop: String = "",
        relaySignatureProvider: ((canonicalHop: String) -> String)? = null,
    ): AegisEnvelope {
        val nextHopNum = hopCount + 1
        val nextTrace = if (hopTrace.contains(relayDeviceId)) hopTrace else hopTrace + relayDeviceId
        val updatedE2EJson = if (!encryptedEnvelopeJson.isNullOrBlank()) {
            try {
                val e2e = JSONObject(encryptedEnvelopeJson)
                val hops = e2e.optJSONArray("relay_hops") ?: JSONArray()
                val nowIso = Instant.now().toString()
                val prev = previousHop.ifBlank { hopTrace.lastOrNull() ?: originDeviceId }
                val canonicalHop = E2EEncryptionEngine.buildCanonicalRelayHop(
                    messageId = messageId,
                    relayDeviceId = relayDeviceId,
                    previousHop = prev,
                    hopNumber = nextHopNum,
                    receivedAtUtc = nowIso,
                    forwardedAtUtc = nowIso,
                )
                val hopSig = try {
                    relaySignatureProvider?.invoke(canonicalHop) ?: ""
                } catch (_: Exception) {
                    ""
                }
                val hopObj = JSONObject().apply {
                    put("relay_device_id", relayDeviceId)
                    put("previous_hop", prev)
                    put("hop_number", nextHopNum)
                    put("received_at", nowIso)
                    put("forwarded_at", nowIso)
                    put("relay_signature_ecdsa", hopSig)
                }
                hops.put(hopObj)
                e2e.put("relay_hops", hops)
                e2e.toString()
            } catch (_: Exception) {
                encryptedEnvelopeJson
            }
        } else {
            null
        }
        return copy(
            hopCount = nextHopNum,
            hopTrace = nextTrace,
            encryptedEnvelopeJson = updatedE2EJson,
        )
    }

    /** Serialize for Nearby Connections peer-to-peer byte transfer. */
    fun toWireJson(): String {
        val traceArr = JSONArray()
        hopTrace.forEach { traceArr.put(it) }

        if (!encryptedEnvelopeJson.isNullOrBlank()) {
            // E2E mode: transmit ONLY ciphertext & signed headers (zero plaintext to relay phones)
            return JSONObject().apply {
                put("frame_type", "ENVELOPE")
                put("protocol", E2EEncryptionEngine.E2E_PROTOCOL_VERSION)
                put("message_id", messageId)
                put("origin_device_id", originDeviceId)
                put("message_type", messageType)
                put("priority", priority)
                put("created_at_utc", createdAtUtc)
                put("expires_at_utc", expiresAtUtc)
                put("hop_count", hopCount)
                put("ttl_hops", ttlHops)
                put("hop_trace", traceArr)
                put("encrypted_envelope", JSONObject(encryptedEnvelopeJson))
            }.toString()
        }

        val payload = JSONObject().apply {
            put("incident_type", incidentType)
            put("description", description)
            put("latitude", latitude)
            put("longitude", longitude)
            put("reported_urgency", priority)
            put("reporter_identifier", originDeviceId)
            put("reported_at", createdAtUtc)
            put("is_sos", isSos)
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
        if (!encryptedEnvelopeJson.isNullOrBlank()) {
            return JSONObject().apply {
                put("message_id", messageId)
                put("message_type", messageType)
                put("sender_device_id", carrierDeviceId)
                put("encrypted_envelope", JSONObject(encryptedEnvelopeJson))
            }
        }
        val payload = JSONObject().apply {
            put("incident_type", incidentType)
            put("description", description)
            put("latitude", latitude)
            put("longitude", longitude)
            put("reported_urgency", priority)
            put("reporter_identifier", originDeviceId)
            put("reported_at", createdAtUtc)
            put("is_sos", isSos)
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
            messageType: String = "SOS_REPORT",
            isSos: Boolean = true,
            ttlHops: Int = 5,
            expiryHours: Long = 72,
            encryptedEnvelopeJson: String? = null,
            messageId: String = UUID.randomUUID().toString(),
            createdAtUtc: String = Instant.now().toString(),
            expiresAtUtc: String = Instant.now().plus(expiryHours, ChronoUnit.HOURS).toString(),
        ): AegisEnvelope {
            return AegisEnvelope(
                messageId = messageId,
                originDeviceId = originDeviceId,
                messageType = messageType,
                priority = priority,
                createdAtUtc = createdAtUtc,
                expiresAtUtc = expiresAtUtc,
                hopCount = 0,
                ttlHops = ttlHops,
                hopTrace = listOf(originDeviceId),
                incidentType = incidentType,
                description = description,
                latitude = latitude,
                longitude = longitude,
                isSos = isSos,
                encryptedEnvelopeJson = encryptedEnvelopeJson,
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
                val traceArr = obj.optJSONArray("hop_trace") ?: JSONArray()
                val trace = buildList {
                    for (i in 0 until traceArr.length()) {
                        add(traceArr.getString(i))
                    }
                }
                val e2eObj = obj.optJSONObject("encrypted_envelope")
                if (e2eObj != null) {
                    val msgType = obj.optString("message_type", e2eObj.optString("message_type", "SOS_REPORT"))
                    return AegisEnvelope(
                        messageId = obj.getString("message_id"),
                        originDeviceId = obj.optString("origin_device_id", e2eObj.optString("original_device_id")),
                        messageType = msgType,
                        priority = obj.optString("priority", if (msgType == "SOS_REPORT") "CRITICAL" else "MEDIUM"),
                        createdAtUtc = obj.getString("created_at_utc"),
                        expiresAtUtc = obj.getString("expires_at_utc"),
                        hopCount = obj.optInt("hop_count", 0),
                        ttlHops = obj.optInt("ttl_hops", 5),
                        hopTrace = trace,
                        incidentType = e2eObj.optString("incident_category", "OTHER"),
                        description = "Encrypted E2E Relay Packet",
                        latitude = 0.0,
                        longitude = 0.0,
                        isSos = msgType == "SOS_REPORT",
                        encryptedEnvelopeJson = e2eObj.toString(),
                    )
                }

                val payload = obj.getJSONObject("payload")
                val msgType = obj.optString("message_type", "SOS_REPORT")
                AegisEnvelope(
                    messageId = obj.getString("message_id"),
                    originDeviceId = obj.getString("origin_device_id"),
                    messageType = msgType,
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
                    isSos = payload.optBoolean("is_sos", msgType == "SOS_REPORT"),
                    encryptedEnvelopeJson = null,
                )
            } catch (_: Exception) {
                null
            }
        }
    }
}
