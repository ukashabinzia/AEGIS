package com.aegis.emergency.crypto

import com.aegis.emergency.protocol.AlertSignatureVerifier
import java.nio.charset.StandardCharsets
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.spec.MGF1ParameterSpec
import java.security.spec.X509EncodedKeySpec
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.OAEPParameterSpec
import javax.crypto.spec.PSource
import javax.crypto.spec.SecretKeySpec

data class HybridEncryptedPayload(
    val wrappedAesKeyRsaOaepB64: String,
    val aesIvB64: String,
    val encryptedPayloadB64: String,
    val originalPayloadHashHex: String,
)

/**
 * Pure JVM-testable hybrid encryption and canonical envelope engine for AEGIS-E2E-2.0.
 *
 * Algorithms:
 * - AES-256-GCM (12-byte IV, 128-bit tag, AAD = "<message_id>|<original_device_id>")
 * - RSA-3072 OAEP with SHA-256 and MGF1-SHA256 (byte-compatible with Python cryptography)
 * - SHA-256 payload digest
 * - ECDSA P-256 verification of the backend's signed RSA key bundle against BuildConfig-pinned key
 */
object E2EEncryptionEngine {
    const val E2E_PROTOCOL_VERSION = "AEGIS-E2E-2.0"
    private const val RSA_KEY_BUNDLE_VERSION = "AEGIS-RSA-KEY-BUNDLE-V1"
    private val secureRandom = SecureRandom()

    fun sha256Hex(data: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(data)
        return digest.joinToString("") { "%02x".format(it) }
    }

    /**
     * Cryptographically verify the backend's RSA-3072 encryption public key bundle against
     * the BuildConfig-pinned ECDSA P-256 public key before trusting or caching it.
     */
    fun verifySignedRsaKeyBundle(
        rsaKeyId: String,
        rsaPublicKeySpkiB64: String,
        bundleSignatureEcdsaB64: String,
        pinnedAlertPublicKeySpkiB64: String,
    ): Boolean {
        if (rsaKeyId.isBlank() || rsaPublicKeySpkiB64.isBlank() || bundleSignatureEcdsaB64.isBlank()) {
            return false
        }
        val canonical = "$RSA_KEY_BUNDLE_VERSION|${rsaKeyId.trim()}|${rsaPublicKeySpkiB64.trim()}"
        return AlertSignatureVerifier.verify(
            canonicalPayload = canonical,
            signatureEcdsaB64 = bundleSignatureEcdsaB64,
            publicKeySpkiB64 = pinnedAlertPublicKeySpkiB64,
        )
    }

    /** Canonical immutable envelope string — byte-identical to Python build_canonical_citizen_envelope. */
    fun buildCanonicalCitizenEnvelope(
        protocolVersion: String,
        messageId: String,
        originalUserId: Int,
        originalDeviceId: String,
        incidentId: String,
        messageType: String,
        incidentCategory: String,
        originalPayloadHashHex: String,
        createdAtUtc: String,
        expiresAtUtc: String,
    ): String {
        return listOf(
            protocolVersion.trim(),
            messageId.trim().lowercase(),
            originalUserId.toString(),
            originalDeviceId.trim(),
            incidentId.trim().lowercase(),
            messageType.trim().uppercase(),
            incidentCategory.trim().uppercase(),
            originalPayloadHashHex.trim().lowercase(),
            AlertSignatureVerifier.normalizeUtcEpochSeconds(createdAtUtc),
            AlertSignatureVerifier.normalizeUtcEpochSeconds(expiresAtUtc),
        ).joinToString("|")
    }

    /** Canonical relay metadata string — byte-identical to Python build_canonical_relay_hop. */
    fun buildCanonicalRelayHop(
        messageId: String,
        relayDeviceId: String,
        previousHop: String,
        hopNumber: Int,
        receivedAtUtc: String,
        forwardedAtUtc: String,
    ): String {
        return listOf(
            messageId.trim().lowercase(),
            relayDeviceId.trim(),
            previousHop.trim(),
            hopNumber.toString(),
            AlertSignatureVerifier.normalizeUtcEpochSeconds(receivedAtUtc),
            AlertSignatureVerifier.normalizeUtcEpochSeconds(forwardedAtUtc),
        ).joinToString("|")
    }

    /**
     * Encrypt a citizen SOS/Report JSON payload using a fresh random AES-256-GCM key,
     * then wrap the AES key using the backend's RSA-3072 public key (OAEP-SHA256 / MGF1-SHA256).
     */
    fun encryptHybrid(
        plaintextJson: String,
        messageId: String,
        originalDeviceId: String,
        backendRsaPublicKeySpkiB64: String,
    ): HybridEncryptedPayload {
        val plaintextBytes = plaintextJson.toByteArray(StandardCharsets.UTF_8)
        val payloadHashHex = sha256Hex(plaintextBytes)

        // 1. Generate random 256-bit AES session key
        val aesKeyGen = KeyGenerator.getInstance("AES").apply { init(256, secureRandom) }
        val aesKeyBytes = aesKeyGen.generateKey().encoded

        // 2. Encrypt plaintext with AES-256-GCM + AAD binding messageId & originalDeviceId
        val iv = ByteArray(12).also { secureRandom.nextBytes(it) }
        val aesCipher = Cipher.getInstance("AES/GCM/NoPadding")
        aesCipher.init(
            Cipher.ENCRYPT_MODE,
            SecretKeySpec(aesKeyBytes, "AES"),
            GCMParameterSpec(128, iv),
        )
        val aad = "${messageId.lowercase()}|$originalDeviceId".toByteArray(StandardCharsets.UTF_8)
        aesCipher.updateAAD(aad)
        val ciphertextBytes = aesCipher.doFinal(plaintextBytes)

        // 3. Wrap AES-256 key using backend RSA-3072 OAEP (SHA-256 + MGF1-SHA256)
        val rsaPubDer = Base64.getDecoder().decode(backendRsaPublicKeySpkiB64.trim())
        val rsaPubKey = KeyFactory.getInstance("RSA").generatePublic(X509EncodedKeySpec(rsaPubDer))
        val oaepParams = OAEPParameterSpec(
            "SHA-256",
            "MGF1",
            MGF1ParameterSpec.SHA256,
            PSource.PSpecified.DEFAULT,
        )
        val rsaCipher = Cipher.getInstance("RSA/ECB/OAEPPadding")
        rsaCipher.init(Cipher.ENCRYPT_MODE, rsaPubKey, oaepParams)
        val wrappedAesBytes = rsaCipher.doFinal(aesKeyBytes)

        // Zero raw AES key bytes after wrapping
        aesKeyBytes.fill(0)

        return HybridEncryptedPayload(
            wrappedAesKeyRsaOaepB64 = Base64.getEncoder().encodeToString(wrappedAesBytes),
            aesIvB64 = Base64.getEncoder().encodeToString(iv),
            encryptedPayloadB64 = Base64.getEncoder().encodeToString(ciphertextBytes),
            originalPayloadHashHex = payloadHashHex,
        )
    }
}
