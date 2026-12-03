package com.aegis.emergency

import com.aegis.emergency.data.local.DeliveryStatus
import com.aegis.emergency.data.sync.BackendSyncClient
import com.aegis.emergency.notifications.AlertNotificationHelper
import com.aegis.emergency.p2p.NearbyRelayManager
import com.aegis.emergency.protocol.AegisAlertEnvelope
import com.aegis.emergency.protocol.AegisEnvelope
import java.time.Instant
import java.time.temporal.ChronoUnit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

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
    fun alertEnvelope_rejectsUnsignedOrExpiredAlerts_andEnforcesTtl() {
        val validSig = "a".repeat(64)
        val futureExpiry = Instant.now().plus(6, ChronoUnit.HOURS).toString()
        val pastExpiry = Instant.now().minus(1, ChronoUnit.HOURS).toString()

        val validAlert = AegisAlertEnvelope(
            alertId = "alert-1",
            title = "Flash Flood Warning",
            description = "Move to higher ground.",
            hazardType = "FLASH_FLOOD",
            severity = "EMERGENCY",
            recordClassification = "INTERNAL_ALERT",
            affectedArea = "Sector F-8",
            regionCode = "PK-ISB",
            sourceName = "AEGIS Operations",
            effectiveFromUtc = Instant.now().toString(),
            effectiveUntilUtc = futureExpiry,
            hopCount = 0,
            ttlHops = 2,
            hopTrace = listOf("android-phoneB"),
            signatureHmac = validSig,
        )
        assertTrue(validAlert.hasValidSignatureFormat())
        assertTrue(validAlert.canForwardTo("android-phoneA"))
        assertFalse(validAlert.canForwardTo("android-phoneB"))

        val unsignedAlert = validAlert.copy(signatureHmac = "forged")
        assertFalse(unsignedAlert.hasValidSignatureFormat())
        assertFalse(unsignedAlert.canForwardTo("android-phoneA"))

        val expiredAlert = validAlert.copy(effectiveUntilUtc = pastExpiry)
        assertTrue(expiredAlert.isExpired())
        assertFalse(expiredAlert.canForwardTo("android-phoneA"))
    }

    @Test
    fun alertNotification_deduplicatesAndSkipsExpiredOrAlreadyStoredAlerts() {
        AlertNotificationHelper.clearSessionCacheForTests()
        assertTrue(AlertNotificationHelper.shouldNotify("alert-notif-1", alreadyStoredInRoom = false, isExpired = false))
        // Duplicate alertId must not trigger a second notification
        assertFalse(AlertNotificationHelper.shouldNotify("alert-notif-1", alreadyStoredInRoom = false, isExpired = false))
        // Already stored in Room or expired must not notify
        assertFalse(AlertNotificationHelper.shouldNotify("alert-notif-2", alreadyStoredInRoom = true, isExpired = false))
        assertFalse(AlertNotificationHelper.shouldNotify("alert-notif-3", alreadyStoredInRoom = false, isExpired = true))
    }
}
