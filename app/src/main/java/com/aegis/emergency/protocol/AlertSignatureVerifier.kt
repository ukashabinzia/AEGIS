package com.aegis.emergency.protocol

import java.nio.charset.StandardCharsets
import java.security.KeyFactory
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.time.Instant
import java.time.OffsetDateTime
import java.util.Base64

/**
 * Cryptographic asymmetric ECDSA (P-256 / SHA256withECDSA) verifier for AEGIS emergency alerts.
 *
 * Uses ONLY the backend's X.509 SPKI public key (never a shared secret or private key).
 * Guarantees that nearby peers cannot forge or tamper with admin-issued alerts relayed offline.
 */
object AlertSignatureVerifier {

    /**
     * Normalize ISO-8601 timestamps ('Z' or '+00:00', with or without fractional seconds)
     * to canonical UTC epoch seconds so backend signing and Android verification match identically.
     */
    fun normalizeUtcEpochSeconds(isoTimestamp: String): String {
        val raw = isoTimestamp.trim()
        if (raw.isEmpty()) return ""
        if (raw.all { it.isDigit() }) return raw
        return try {
            Instant.parse(raw).epochSecond.toString()
        } catch (_: Exception) {
            try {
                OffsetDateTime.parse(raw).toInstant().epochSecond.toString()
            } catch (_: Exception) {
                raw
            }
        }
    }

    fun buildCanonicalPayload(
        alertId: String,
        recordClassification: String,
        hazardType: String,
        severity: String,
        title: String,
        description: String,
        affectedArea: String,
        regionCode: String,
        sourceName: String,
        effectiveUntilUtc: String,
        ttlHops: Int,
    ): String {
        val resolvedArea = affectedArea.ifBlank { regionCode }
        return listOf(
            alertId.trim(),
            recordClassification.trim(),
            hazardType.trim(),
            severity.trim(),
            title.trim(),
            description.trim(),
            resolvedArea.trim(),
            regionCode.trim(),
            sourceName.trim(),
            normalizeUtcEpochSeconds(effectiveUntilUtc),
            ttlHops.toString(),
        ).joinToString("|")
    }

    /**
     * Cryptographically verifies an ASN.1 DER Base64 ECDSA P-256 signature against the
     * Base64-encoded X.509 SPKI public key.
     */
    fun verify(
        canonicalPayload: String,
        signatureEcdsaB64: String,
        publicKeySpkiB64: String,
    ): Boolean {
        if (signatureEcdsaB64.isBlank() || publicKeySpkiB64.isBlank()) return false
        return try {
            val pubBytes = Base64.getDecoder().decode(publicKeySpkiB64.trim())
            val sigBytes = Base64.getDecoder().decode(signatureEcdsaB64.trim())
            val keySpec = X509EncodedKeySpec(pubBytes)
            val publicKey = KeyFactory.getInstance("EC").generatePublic(keySpec)
            val verifier = Signature.getInstance("SHA256withECDSA")
            verifier.initVerify(publicKey)
            verifier.update(canonicalPayload.toByteArray(StandardCharsets.UTF_8))
            verifier.verify(sigBytes)
        } catch (_: Exception) {
            false
        }
    }
}
