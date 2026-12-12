package com.aegis.emergency

import com.aegis.emergency.crypto.E2EEncryptionEngine
import com.aegis.emergency.data.local.DeliveryStatus
import com.aegis.emergency.data.sync.BackendSyncClient
import com.aegis.emergency.notifications.AlertNotificationHelper
import com.aegis.emergency.p2p.NearbyRelayManager
import com.aegis.emergency.protocol.AegisAlertEnvelope
import com.aegis.emergency.protocol.AegisEnvelope
import com.aegis.emergency.protocol.AlertSignatureVerifier
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.charset.StandardCharsets
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.security.spec.MGF1ParameterSpec
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.Base64
import javax.crypto.AEADBadTagException
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.OAEPParameterSpec
import javax.crypto.spec.PSource
import javax.crypto.spec.SecretKeySpec

class RetryPolicyTest {

    @Test
    fun peerRetryPolicy_usesBoundedExponentialBackoff_andPreservesMessageAtLimit() {
        assertEquals(DeliveryStatus.RETRY_PENDING to 15_000L, NearbyRelayManager.nextPeerRetryState(1))
        assertEquals(DeliveryStatus.RETRY_PENDING to 30_000L, NearbyRelayManager.nextPeerRetryState(2))
        assertEquals(DeliveryStatus.RETRY_PENDING to 60_000L, NearbyRelayManager.nextPeerRetryState(3))
        assertEquals(DeliveryStatus.RETRY_PENDING to 120_000L, NearbyRelayManager.nextPeerRetryState(4))
        assertEquals(DeliveryStatus.RETRY_PENDING to 240_000L, NearbyRelayManager.nextPeerRetryState(5))

        val (finalStatus, finalDelay) = NearbyRelayManager.nextPeerRetryState(6)
        assertEquals(DeliveryStatus.DELIVERY_FAILED, finalStatus)
        assertNull(finalDelay)
    }

    @Test
    fun cloudRetryPolicy_usesBoundedBackoff_andDistinguishesQueuedFromFailed() {
        assertEquals(DeliveryStatus.QUEUED_FOR_CLOUD to 30_000L, BackendSyncClient.nextCloudRetryState(1))
        assertEquals(DeliveryStatus.RETRY_PENDING to 60_000L, BackendSyncClient.nextCloudRetryState(2))
        assertEquals(DeliveryStatus.RETRY_PENDING to 120_000L, BackendSyncClient.nextCloudRetryState(3))
        assertEquals(DeliveryStatus.RETRY_PENDING to 240_000L, BackendSyncClient.nextCloudRetryState(4))

        val (finalStatus, finalDelay) = BackendSyncClient.nextCloudRetryState(5)
        assertEquals(DeliveryStatus.DELIVERY_FAILED, finalStatus)
        assertNull(finalDelay)
    }

    @Test
    fun envelope_enforcesTtlAndLoopPrevention() {
        val env = AegisEnvelope.createNewSos(
            originDeviceId = "android-phoneA",
            incidentType = "FLOOD",
            description = "Water rising",
            latitude = 33.6844,
            longitude = 73.0479,
            ttlHops = 2,
        )
        assertFalse(env.canForwardTo("android-phoneA"))
        assertTrue(env.canForwardTo("android-phoneB"))

        val hop1 = env.withRelayHop("android-phoneB")
        assertEquals(1, hop1.hopCount)
        assertFalse(hop1.canForwardTo("android-phoneB"))
        assertTrue(hop1.canForwardTo("android-phoneC"))

        val hop2 = hop1.withRelayHop("android-phoneC")
        assertEquals(2, hop2.hopCount)
        assertFalse(hop2.canForwardTo("android-phoneD"))
    }

    @Test
    fun alertEnvelope_cryptographicallyVerifiesEcdsaP256_andRejectsTamperingOrExpiry() {
        val kpg = KeyPairGenerator.getInstance("EC").apply {
            initialize(ECGenParameterSpec("secp256r1"))
        }
        val keyPair = kpg.generateKeyPair()
        val pubSpkiB64 = Base64.getEncoder().encodeToString(keyPair.public.encoded)
        val futureExpiry = Instant.now().plus(6, ChronoUnit.HOURS).toString()
        val pastExpiry = Instant.now().minus(1, ChronoUnit.HOURS).toString()

        val unsignedAlert = AegisAlertEnvelope(
            alertId = "alert-ecdsa-1",
            title = "Flash Flood Warning",
            description = "Move to higher ground immediately.",
            hazardType = "FLASH_FLOOD",
            severity = "EMERGENCY",
            recordClassification = "INTERNAL_ALERT",
            affectedArea = "Sector F-8",
            regionCode = "PK-ISB",
            sourceName = "AEGIS Operations",
            effectiveFromUtc = Instant.now().toString(),
            effectiveUntilUtc = futureExpiry,
            hopCount = 0,
            ttlHops = 3,
            hopTrace = listOf("android-phoneB"),
        )
        val signer = Signature.getInstance("SHA256withECDSA").apply {
            initSign(keyPair.private)
            update(unsignedAlert.canonicalPayload().toByteArray(StandardCharsets.UTF_8))
        }
        val validSigB64 = Base64.getEncoder().encodeToString(signer.sign())
        val signedAlert = unsignedAlert.copy(signatureEcdsa = validSigB64)

        // Authentic ECDSA signature verifies cleanly and allows forwarding to unseen peer
        assertTrue(signedAlert.verifyCryptographicSignature(pubSpkiB64))
        assertTrue(signedAlert.canForwardTo("android-phoneA", pubSpkiB64))
        assertFalse(signedAlert.canForwardTo("android-phoneB", pubSpkiB64))

        // Tampering with title, severity, or classification MUST fail cryptographic verification
        val tamperedTitle = signedAlert.copy(title = "Forged Evacuation Order")
        assertFalse(tamperedTitle.verifyCryptographicSignature(pubSpkiB64))
        assertFalse(tamperedTitle.canForwardTo("android-phoneA", pubSpkiB64))

        val tamperedClass = signedAlert.copy(recordClassification = "OFFICIAL_WARNING")
        assertFalse(tamperedClass.verifyCryptographicSignature(pubSpkiB64))

        // Expired alert MUST not be forwarded even if signature was originally valid
        val expiredAlert = signedAlert.copy(effectiveUntilUtc = pastExpiry)
        assertTrue(expiredAlert.isExpired())
        assertFalse(expiredAlert.canForwardTo("android-phoneA", pubSpkiB64))

        // Wrong public key MUST fail verification
        val otherKeyPair = kpg.generateKeyPair()
        val wrongPubB64 = Base64.getEncoder().encodeToString(otherKeyPair.public.encoded)
        assertFalse(AlertSignatureVerifier.verify(signedAlert.canonicalPayload(), validSigB64, wrongPubB64))

        // Canonical timestamp parity: Django Python isoformat ('+00:00') and DRF JSON ('Z') MUST match identically
        val pyIso = "2026-12-03T19:56:05.854000+00:00"
        val drfIso = "2026-12-03T19:56:05.854000Z"
        assertEquals(
            AlertSignatureVerifier.normalizeUtcEpochSeconds(pyIso),
            AlertSignatureVerifier.normalizeUtcEpochSeconds(drfIso),
        )
        assertEquals("1796327765", AlertSignatureVerifier.normalizeUtcEpochSeconds(drfIso))

        // Unparseable expiry timestamp MUST fail closed (treated as expired)
        val malformedExpiry = signedAlert.copy(effectiveUntilUtc = "not-a-timestamp")
        assertTrue(malformedExpiry.isExpired())
        assertFalse(malformedExpiry.canForwardTo("android-phoneA", pubSpkiB64))
    }

    @Test
    fun alertNotification_deduplicatesAndSkipsExpiredOrAlreadyStoredAlerts() {
        AlertNotificationHelper.clearSessionCacheForTests()
        assertTrue(AlertNotificationHelper.shouldNotify("alert-notif-1", alreadyStoredInRoom = false, isExpired = false))
        assertFalse(AlertNotificationHelper.shouldNotify("alert-notif-1", alreadyStoredInRoom = false, isExpired = false))
        assertFalse(AlertNotificationHelper.shouldNotify("alert-notif-2", alreadyStoredInRoom = true, isExpired = false))
        assertFalse(AlertNotificationHelper.shouldNotify("alert-notif-3", alreadyStoredInRoom = false, isExpired = true))
    }

    @Test
    fun e2eHybridEncryption_roundTripsRsaOaepAesGcmAndRejectsTamperedCiphertext() {
        val rsaKpg = KeyPairGenerator.getInstance("RSA").apply { initialize(3072) }
        val rsaKp = rsaKpg.generateKeyPair()
        val rsaPubB64 = Base64.getEncoder().encodeToString(rsaKp.public.encoded)

        val msgId = "11111111-2222-3333-4444-555555555555"
        val deviceId = "android-ukasha-001"
        val plaintext = """{"incident_type":"MEDICAL","description":"Trapped on 2nd floor","latitude":33.68,"longitude":73.04}"""

        val encrypted = E2EEncryptionEngine.encryptHybrid(
            plaintextJson = plaintext,
            messageId = msgId,
            originalDeviceId = deviceId,
            backendRsaPublicKeySpkiB64 = rsaPubB64,
        )

        assertFalse(encrypted.encryptedPayloadB64.contains("Trapped"))

        val oaepParams = OAEPParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec.SHA256, PSource.PSpecified.DEFAULT)
        val rsaDecrypt = Cipher.getInstance("RSA/ECB/OAEPPadding").apply {
            init(Cipher.DECRYPT_MODE, rsaKp.private, oaepParams)
        }
        val aesKey = rsaDecrypt.doFinal(Base64.getDecoder().decode(encrypted.wrappedAesKeyRsaOaepB64))
        assertEquals(32, aesKey.size)

        val iv = Base64.getDecoder().decode(encrypted.aesIvB64)
        val ct = Base64.getDecoder().decode(encrypted.encryptedPayloadB64)
        val aad = "${msgId.lowercase()}|$deviceId".toByteArray(StandardCharsets.UTF_8)
        val aesDecrypt = Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(Cipher.DECRYPT_MODE, SecretKeySpec(aesKey, "AES"), GCMParameterSpec(128, iv))
            updateAAD(aad)
        }
        val recovered = String(aesDecrypt.doFinal(ct), StandardCharsets.UTF_8)
        assertEquals(plaintext, recovered)
        assertEquals(E2EEncryptionEngine.sha256Hex(recovered.toByteArray(StandardCharsets.UTF_8)), encrypted.originalPayloadHashHex)

        val tamperedCt = ct.copyOf().also { it[0] = (it[0].toInt() xor 0xFF).toByte() }
        var tagFailed = false
        try {
            val badCipher = Cipher.getInstance("AES/GCM/NoPadding").apply {
                init(Cipher.DECRYPT_MODE, SecretKeySpec(aesKey, "AES"), GCMParameterSpec(128, iv))
                updateAAD(aad)
            }
            badCipher.doFinal(tamperedCt)
        } catch (_: AEADBadTagException) {
            tagFailed = true
        }
        assertTrue(tagFailed)

        val ecKpg = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }
        val ecKp = ecKpg.generateKeyPair()
        val ecPubB64 = Base64.getEncoder().encodeToString(ecKp.public.encoded)
        val canonicalBundle = "AEGIS-RSA-KEY-BUNDLE-V1|rsa3072-abc|$rsaPubB64"
        val bundleSig = Signature.getInstance("SHA256withECDSA").run {
            initSign(ecKp.private)
            update(canonicalBundle.toByteArray(StandardCharsets.UTF_8))
            Base64.getEncoder().encodeToString(sign())
        }
        assertTrue(E2EEncryptionEngine.verifySignedRsaKeyBundle("rsa3072-abc", rsaPubB64, bundleSig, ecPubB64))
        assertFalse(E2EEncryptionEngine.verifySignedRsaKeyBundle("rsa3072-tampered", rsaPubB64, bundleSig, ecPubB64))
    }

    @Test
    fun nearbyConnectionTieBreaker_preventsMutualCollisionBetweenTwoPeers() {
        val phoneA = "AEGIS:android-1111aaaa"
        val phoneB = "AEGIS:android-9999zzzz"
        // Exactly one peer initiates immediately; the other waits for fallback
        assertTrue(NearbyRelayManager.shouldInitiateImmediately(phoneA, phoneB))
        assertFalse(NearbyRelayManager.shouldInitiateImmediately(phoneB, phoneA))
    }
}
