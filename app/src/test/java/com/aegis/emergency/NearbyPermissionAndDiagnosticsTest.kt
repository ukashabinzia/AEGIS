package com.aegis.emergency

import android.Manifest
import com.aegis.emergency.p2p.NearbyPermissionHelper
import com.aegis.emergency.p2p.PermissionActionResult
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NearbyPermissionAndDiagnosticsTest {

    @Test
    fun missingCoarseLocationOnAndroid12To15_isDetectedAsRequiredNearbyPermission() {
        for (sdk in listOf(31, 32, 33, 34, 35)) {
            val grantedExceptCoarse = setOf(
                Manifest.permission.BLUETOOTH_SCAN,
                Manifest.permission.BLUETOOTH_ADVERTISE,
                Manifest.permission.BLUETOOTH_CONNECT,
                Manifest.permission.NEARBY_WIFI_DEVICES,
            )
            val missing = NearbyPermissionHelper.missingRequiredNearbyPermissions(sdk) { it in grantedExceptCoarse }
            assertTrue("Expected ACCESS_COARSE_LOCATION missing on API $sdk", missing.contains(Manifest.permission.ACCESS_COARSE_LOCATION))
        }
    }

    @Test
    fun missingOptionalNotificationPermission_doesNotBlockNearbyRelay() {
        val allNearbyApi34 = setOf(
            Manifest.permission.ACCESS_COARSE_LOCATION,
            Manifest.permission.BLUETOOTH_SCAN,
            Manifest.permission.BLUETOOTH_ADVERTISE,
            Manifest.permission.BLUETOOTH_CONNECT,
            Manifest.permission.NEARBY_WIFI_DEVICES,
        )
        val eval = NearbyPermissionHelper.evaluateAction(
            sdkInt = 34,
            hasRequestedBefore = false,
            isGranted = { it in allNearbyApi34 },
            shouldShowRationale = { false },
        )
        assertTrue(eval.hasAllRequiredNearby)
        assertEquals(PermissionActionResult.ALL_GRANTED, eval.action)
        assertTrue(eval.missingOptionalUx.contains(Manifest.permission.POST_NOTIFICATIONS))
    }

    @Test
    fun permissionsButton_requestsRuntimeFirst_thenOpensSettingsOnPermanentDenial() {
        // First tap: launches Android runtime permission dialog
        val firstTap = NearbyPermissionHelper.evaluateAction(
            sdkInt = 34,
            hasRequestedBefore = false,
            isGranted = { false },
            shouldShowRationale = { false },
        )
        assertEquals(PermissionActionResult.REQUEST_RUNTIME, firstTap.action)
        assertTrue(firstTap.allMissingToRequest.contains(Manifest.permission.ACCESS_COARSE_LOCATION))

        // Permanently denied (requested before + rationale false): opens App Settings
        val permDenied = NearbyPermissionHelper.evaluateAction(
            sdkInt = 34,
            hasRequestedBefore = true,
            isGranted = { false },
            shouldShowRationale = { false },
        )
        assertEquals(PermissionActionResult.OPEN_SETTINGS, permDenied.action)
    }

    @Test
    fun returningFromSettingsAfterGrantingPermissions_transitionsToAllGranted() {
        var granted = mutableSetOf<String>()
        val before = NearbyPermissionHelper.evaluateAction(
            sdkInt = 33,
            hasRequestedBefore = true,
            isGranted = { it in granted },
            shouldShowRationale = { false },
        )
        assertFalse(before.hasAllRequiredNearby)
        assertEquals(PermissionActionResult.OPEN_SETTINGS, before.action)

        // User grants required permissions in Android Settings and returns (ON_RESUME)
        granted.addAll(NearbyPermissionHelper.requiredNearbyPermissionsForSdk(33))
        val afterResume = NearbyPermissionHelper.evaluateAction(
            sdkInt = 33,
            hasRequestedBefore = true,
            isGranted = { it in granted },
            shouldShowRationale = { false },
        )
        assertTrue(afterResume.hasAllRequiredNearby)
        assertEquals(PermissionActionResult.ALL_GRANTED, afterResume.action)
    }

    @Test
    fun discoveryError8034_mapsToExactCoarseLocationBlockedMessage() {
        val msg = NearbyPermissionHelper.formatDiscoveryFailureReason(
            "8034: MISSING_PERMISSION_ACCESS_COARSE_LOCATION"
        )
        assertEquals("Discovery blocked: Coarse location permission required", msg)

        val btScanMsg = NearbyPermissionHelper.formatDiscoveryFailureReason(
            "8030: MISSING_PERMISSION_BLUETOOTH_SCAN"
        )
        assertEquals("Discovery blocked: Bluetooth scan permission required", btScanMsg)
    }

    @Test
    fun repeatedRelaySetupTaps_doNotLaunchDuplicateServiceInstances() {
        // Blocked when permissions are missing
        assertFalse(
            NearbyPermissionHelper.shouldLaunchNewRelayService(
                serviceCurrentlyRunning = false,
                hasAllRequiredNearbyPermissions = false,
            )
        )
        // First tap after permissions are granted launches the service
        assertTrue(
            NearbyPermissionHelper.shouldLaunchNewRelayService(
                serviceCurrentlyRunning = false,
                hasAllRequiredNearbyPermissions = true,
            )
        )
        // Repeated tap while service is already running does NOT launch a duplicate instance
        assertFalse(
            NearbyPermissionHelper.shouldLaunchNewRelayService(
                serviceCurrentlyRunning = true,
                hasAllRequiredNearbyPermissions = true,
            )
        )
    }
}
