package com.aegis.emergency.protocol

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant

/**
 * Signed AEGIS-DTN-1.0 Alert Envelope for online + offline Nearby Connections store-and-forward.
 * Carries asymmetric ECDSA P-256 `signatureEcdsa` (verified cryptographically using ONLY the
 * backend's public key so arbitrary nearby peers cannot forge or tamper with admin alerts).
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
    val signatureHmac: String = "",
    val signatureEcdsa: String = "",
) {
    fun isExpired(now: Instant = Instant.now()): Boolean {
        return try {
            Instant.parse(effectiveUntilUtc.trim()).isBefore(now)
        } catch (_: Exception) {
            try {
                java.time.OffsetDateTime.parse(effectiveUntilUtc.trim()).toInstant().isBefore(now)
            } catch (_: Exception) {
                // Fail closed: unparseable expiry timestamps are treated as expired
                true
            }
        }
    }

    fun canonicalPayload(): String = AlertSignatureVerifier.buildCanonicalPayload(
        alertId = alertId,
        recordClassification = recordClassification,
        hazardType = hazardType,
        severity = severity,
        title = title,
        description = description,
        affectedArea = affectedArea,
        regionCode = regionCode,
        sourceName = sourceName,
        effectiveUntilUtc = effectiveUntilUtc,
        ttlHops = ttlHops,
    )

    /** Real asymmetric ECDSA P-256 verification using the pinned backend public key. */
    fun verifyCryptographicSignature(publicKeySpkiB64: String): Boolean {
        if (signatureEcdsa.isBlank() || publicKeySpkiB64.isBlank()) return false
        return AlertSignatureVerifier.verify(
            canonicalPayload = canonicalPayload(),
            signatureEcdsaB64 = signatureEcdsa,
            publicKeySpkiB64 = publicKeySpkiB64,
        )
    }

    fun canForwardTo(peerDeviceId: String, publicKeySpkiB64: String): Boolean {
        return !isExpired() &&
            verifyCryptographicSignature(publicKeySpkiB64) &&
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
            put("signature_ecdsa", signatureEcdsa)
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
                val sigEcdsa = obj.optString("signature_ecdsa", "")
                if (sigEcdsa.isBlank()) return null
                AegisAlertEnvelope(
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
                    signatureEcdsa = sigEcdsa,
                )
            } catch (_: Exception) {
                null
            }
        }
    }
}
