package com.aegis.emergency.p2p

import android.Manifest
import android.os.Build

enum class PermissionActionResult {
    ALL_GRANTED,
    REQUEST_RUNTIME,
    OPEN_SETTINGS,
}

data class PermissionEvaluation(
    val missingRequiredNearby: List<String>,
    val missingOptionalUx: List<String>,
    val action: PermissionActionResult,
) {
    val hasAllRequiredNearby: Boolean
        get() = missingRequiredNearby.isEmpty()

    val allMissingToRequest: List<String>
        get() = (missingRequiredNearby + missingOptionalUx).distinct()
}

/**
 * Pure, API-level-accurate permission and error-mapping helper for Google Play Services
 * Nearby Connections (19.3.0, Strategy.P2P_CLUSTER) across Android 8–15+.
 *
 * Key SDK requirement:
 * - Play Services Nearby Connections 19.3.0 requires ACCESS_COARSE_LOCATION at runtime
 *   on Android 12–15+ (otherwise startDiscovery fails with 8034: MISSING_PERMISSION_ACCESS_COARSE_LOCATION).
 * - Android 12+ (API 31+) additionally requires BLUETOOTH_SCAN, BLUETOOTH_ADVERTISE, BLUETOOTH_CONNECT.
 * - Android 13+ (API 33+) additionally requires NEARBY_WIFI_DEVICES.
 * - Android 10–11 (API 29–30) requires ACCESS_FINE_LOCATION and ACCESS_COARSE_LOCATION.
 * - POST_NOTIFICATIONS (API 33+) is optional UX and NEVER blocks P2P relay startup.
 */
object NearbyPermissionHelper {

    fun requiredNearbyPermissionsForSdk(sdkInt: Int = Build.VERSION.SDK_INT): List<String> {
        return buildList {
            // Required by Google Play Services Nearby Connections 19.3.0 across all supported Android versions
            add(Manifest.permission.ACCESS_COARSE_LOCATION)
            if (sdkInt < Build.VERSION_CODES.S) {
                if (sdkInt >= Build.VERSION_CODES.Q) {
                    add(Manifest.permission.ACCESS_FINE_LOCATION)
                }
            } else {
                add(Manifest.permission.BLUETOOTH_SCAN)
                add(Manifest.permission.BLUETOOTH_ADVERTISE)
                add(Manifest.permission.BLUETOOTH_CONNECT)
            }
            if (sdkInt >= Build.VERSION_CODES.TIRAMISU) {
                add(Manifest.permission.NEARBY_WIFI_DEVICES)
            }
        }
    }

    fun optionalUxPermissionsForSdk(sdkInt: Int = Build.VERSION.SDK_INT): List<String> {
        return buildList {
            add(Manifest.permission.ACCESS_FINE_LOCATION)
            if (sdkInt >= Build.VERSION_CODES.TIRAMISU) {
                add(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }

    fun missingRequiredNearbyPermissions(
        sdkInt: Int = Build.VERSION.SDK_INT,
        isGranted: (String) -> Boolean,
    ): List<String> {
        return requiredNearbyPermissionsForSdk(sdkInt).filterNot(isGranted)
    }

    /**
     * Evaluate current permission state and decide whether tapping Permissions / Relay Setup
     * should start the relay immediately, launch Android's runtime permission dialog, or
     * open Android App Settings (when required permissions were permanently denied).
     */
    fun evaluateAction(
        sdkInt: Int = Build.VERSION.SDK_INT,
        hasRequestedBefore: Boolean,
        isGranted: (String) -> Boolean,
        shouldShowRationale: (String) -> Boolean,
    ): PermissionEvaluation {
        val missingRequired = missingRequiredNearbyPermissions(sdkInt, isGranted)
        val missingOptional = optionalUxPermissionsForSdk(sdkInt)
            .filterNot(isGranted)
            .filterNot { it in missingRequired }

        if (missingRequired.isEmpty()) {
            return PermissionEvaluation(
                missingRequiredNearby = emptyList(),
                missingOptionalUx = missingOptional,
                action = PermissionActionResult.ALL_GRANTED,
            )
        }

        // Permanent denial detection: if we have already asked before and Android will no longer
        // show a rationale dialog for any missing required permission, guide the user to Settings.
        val permanentlyDenied = hasRequestedBefore && missingRequired.any { !shouldShowRationale(it) }
        return PermissionEvaluation(
            missingRequiredNearby = missingRequired,
            missingOptionalUx = missingOptional,
            action = if (permanentlyDenied) {
                PermissionActionResult.OPEN_SETTINGS
            } else {
                PermissionActionResult.REQUEST_RUNTIME
            },
        )
    }

    fun friendlyPermissionName(permission: String): String = when (permission) {
        Manifest.permission.ACCESS_COARSE_LOCATION -> "Coarse Location"
        Manifest.permission.ACCESS_FINE_LOCATION -> "Precise Location"
        Manifest.permission.BLUETOOTH_SCAN -> "Bluetooth Scan"
        Manifest.permission.BLUETOOTH_ADVERTISE -> "Bluetooth Advertise"
        Manifest.permission.BLUETOOTH_CONNECT -> "Bluetooth Connect"
        Manifest.permission.NEARBY_WIFI_DEVICES -> "Nearby Wi-Fi Devices"
        Manifest.permission.POST_NOTIFICATIONS -> "Notifications"
        else -> permission.substringAfterLast('.')
    }

    /**
     * Map raw Nearby Connections SDK error strings/codes to accurate, human-readable diagnostics.
     */
    fun formatDiscoveryFailureReason(rawError: String?): String {
        val text = rawError.orEmpty()
        return when {
            text.contains("8034") || text.contains("MISSING_PERMISSION_ACCESS_COARSE_LOCATION", ignoreCase = true) ->
                "Discovery blocked: Coarse location permission required"
            text.contains("8035") || text.contains("MISSING_PERMISSION_ACCESS_FINE_LOCATION", ignoreCase = true) ->
                "Discovery blocked: Location permission required"
            text.contains("8030") || text.contains("MISSING_PERMISSION_BLUETOOTH_SCAN", ignoreCase = true) ->
                "Discovery blocked: Bluetooth scan permission required"
            text.contains("8031") || text.contains("MISSING_PERMISSION_BLUETOOTH_ADVERTISE", ignoreCase = true) ->
                "Advertising blocked: Bluetooth advertise permission required"
            text.contains("8032") || text.contains("MISSING_PERMISSION_BLUETOOTH_CONNECT", ignoreCase = true) ->
                "Discovery blocked: Bluetooth connect permission required"
            text.contains("8036") || text.contains("MISSING_PERMISSION_NEARBY_WIFI_DEVICES", ignoreCase = true) ->
                "Discovery blocked: Nearby Wi-Fi permission required"
            text.contains("8007") || text.contains("RADIO_ERROR", ignoreCase = true) ->
                "Discovery blocked: Enable Bluetooth and Wi-Fi radios"
            text.isBlank() -> "Discovery failed: Check Nearby permissions & radios"
            else -> "Discovery failed: $text"
        }
    }

    /**
     * Guard against duplicate foreground service starts when the user taps Relay Setup repeatedly
     * or when ON_RESUME triggers while the relay service is already running.
     */
    fun shouldLaunchNewRelayService(
        serviceCurrentlyRunning: Boolean,
        hasAllRequiredNearbyPermissions: Boolean,
    ): Boolean {
        return hasAllRequiredNearbyPermissions && !serviceCurrentlyRunning
    }
}
