package com.aegis.emergency.protocol

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant

/**
 * Signed AEGIS-DTN-1.0 Alert Envelope for online + offline Nearby Connections store-and-forward.
 * Carries server-generated HMAC-SHA256 `signatureHmac` so arbitrary nearby peers cannot forge
 * or impersonate administrator-issued emergency alerts.
 */
data class AegisAlertEnvelope(
    val alertId: String,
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
    val hopTrace: List<String> = emptyList(),
    val signatureHmac: String,
) {
    fun isExpired(now: Instant = Instant.now()): Boolean {
        return try {
            Instant.parse(effectiveUntilUtc).isBefore(now)
        } catch (_: Exception) {
            false
        }
    }

    /** Basic structural authenticity guard: requires 64-char server HMAC-SHA256 hex digest. */
    fun hasValidSignatureFormat(): Boolean {
        return signatureHmac.length == 64 && signatureHmac.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }
    }

    fun canForwardTo(peerDeviceId: String): Boolean {
        return !isExpired() &&
            hasValidSignatureFormat() &&
            hopCount < ttlHops &&
            !hopTrace.contains(peerDeviceId)
    }

    fun withRelayHop(relayDeviceId: String): AegisAlertEnvelope {
        val nextTrace = if (hopTrace.contains(relayDeviceId)) hopTrace else hopTrace + relayDeviceId
        return copy(hopCount = hopCount + 1, hopTrace = nextTrace)
    }

    fun toWireJson(): String {
        val traceArr = JSONArray()
        hopTrace.forEach { traceArr.put(it) }
        return JSONObject().apply {
            put("frame_type", "ALERT_ENVELOPE")
            put("protocol", AegisEnvelope.PROTOCOL_VERSION)
            put("alert_id", alertId)
            put("title", title)
            put("description", description)
            put("hazard_type", hazardType)
            put("severity", severity)
            put("record_classification", recordClassification)
            put("affected_area", affectedArea)
            put("region_code", regionCode)
            put("source_name", sourceName)
            put("effective_from", effectiveFromUtc)
            put("effective_until", effectiveUntilUtc)
            put("hop_count", hopCount)
            put("ttl_hops", ttlHops)
            put("hop_trace", traceArr)
            put("signature_hmac", signatureHmac)
        }.toString()
    }

    companion object {
        fun buildAlertAckJson(alertId: String, receiverDeviceId: String): String {
            return JSONObject().apply {
                put("frame_type", "ALERT_ACK")
                put("protocol", AegisEnvelope.PROTOCOL_VERSION)
                put("alert_id", alertId)
                put("receiver_device_id", receiverDeviceId)
                put("acked_at_utc", Instant.now().toString())
            }.toString()
        }

        fun fromWireJson(raw: String): AegisAlertEnvelope? {
            return try {
                val obj = JSONObject(raw)
                if (obj.optString("frame_type") != "ALERT_ENVELOPE") return null
                val traceArr = obj.optJSONArray("hop_trace") ?: JSONArray()
                val trace = buildList {
                    for (i in 0 until traceArr.length()) add(traceArr.getString(i))
                }
                val env = AegisAlertEnvelope(
                    alertId = obj.getString("alert_id"),
                    title = obj.getString("title"),
                    description = obj.getString("description"),
                    hazardType = obj.optString("hazard_type", "PUBLIC_SAFETY"),
                    severity = obj.optString("severity", "WARNING"),
                    recordClassification = obj.optString("record_classification", "INTERNAL_ALERT"),
                    affectedArea = obj.optString("affected_area", ""),
                    regionCode = obj.optString("region_code", ""),
                    sourceName = obj.optString("source_name", "AEGIS Operations"),
                    effectiveFromUtc = obj.optString("effective_from", Instant.now().toString()),
                    effectiveUntilUtc = obj.getString("effective_until"),
                    hopCount = obj.optInt("hop_count", 0),
                    ttlHops = obj.optInt("ttl_hops", 5),
                    hopTrace = trace,
                    signatureHmac = obj.optString("signature_hmac", ""),
                )
                if (!env.hasValidSignatureFormat()) return null
                env
            } catch (_: Exception) {
                null
            }
        }
    }
}
