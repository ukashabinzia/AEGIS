package com.aegis.emergency.p2p

import android.content.Context
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.util.Log
import androidx.core.content.ContextCompat
import com.aegis.emergency.crypto.DeviceIdentityCrypto
import com.aegis.emergency.data.local.AegisDatabase
import com.aegis.emergency.data.local.AlertDeliveryStatus
import com.aegis.emergency.data.local.AlertEntity
import com.aegis.emergency.data.local.DeliveryStatus
import com.aegis.emergency.data.local.SeenMessageEntity
import com.aegis.emergency.data.sync.AegisPreferences
import com.aegis.emergency.data.sync.BackendSyncClient
import com.aegis.emergency.data.sync.SyncWorker
import com.aegis.emergency.data.sync.toAlertEnvelope
import com.aegis.emergency.data.sync.toEnvelope
import com.aegis.emergency.data.sync.toOutboxEntity
import com.aegis.emergency.notifications.AlertNotificationHelper
import com.aegis.emergency.protocol.AegisAlertEnvelope
import com.aegis.emergency.protocol.AegisEnvelope
import com.google.android.gms.nearby.Nearby
import com.google.android.gms.nearby.connection.AdvertisingOptions
import com.google.android.gms.nearby.connection.ConnectionInfo
import com.google.android.gms.nearby.connection.ConnectionLifecycleCallback
import com.google.android.gms.nearby.connection.ConnectionResolution
import com.google.android.gms.nearby.connection.ConnectionsStatusCodes
import com.google.android.gms.nearby.connection.DiscoveredEndpointInfo
import com.google.android.gms.nearby.connection.DiscoveryOptions
import com.google.android.gms.nearby.connection.EndpointDiscoveryCallback
import com.google.android.gms.nearby.connection.Payload
import com.google.android.gms.nearby.connection.PayloadCallback
import com.google.android.gms.nearby.connection.PayloadTransferUpdate
import com.google.android.gms.nearby.connection.Strategy
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.nio.charset.StandardCharsets
import java.time.Instant
import java.util.concurrent.ConcurrentHashMap

data class PeerState(
    val endpointId: String,
    val peerName: String,
    val connected: Boolean,
)

data class MeshDiagnosticEvent(
    val timestampUtc: String,
    val stage: String,
    val detail: String,
)

/**
 * Genuine Google Nearby Connections (Strategy.P2P_CLUSTER) manager implementing
 * automatic offline-first P2P relay and Dynamic Gateway-First Routing.
 *
 * Key reliability fixes:
 * - Deterministic connection tie-breaker prevents simultaneous mutual requestConnection()
 *   collisions in P2P_CLUSTER when two phones discover each other simultaneously.
 * - Tracks advertisingActive and discoveryActive independently so a partial radio failure
 *   automatically recovers without being masked by the other half.
 * - Preserves peerName immediately in onConnectionInitiated so inbound connections track
 *   peer identity cleanly for hop-loop prevention.
 * - Zero dependency on internet, DNS, Render, or Neon for local P2P discovery & relay.
 * - Emits structured developer-only diagnostics to Logcat (tag: AEGIS_P2P) and a bounded
 *   40-entry ring buffer without ever logging keys, secrets, or sensitive payloads.
 */
class NearbyRelayManager private constructor(private val context: Context) {
    private val serviceId = "com.aegis.emergency.dtn.v1"
    private val strategy = Strategy.P2P_CLUSTER
    private val connectionsClient = Nearby.getConnectionsClient(context)
    private val connectivityManager =
        context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val localDeviceId = AegisPreferences.getOrCreateDeviceId(context)
    private val localEndpointName = "AEGIS:$localDeviceId"
    private val syncClient = BackendSyncClient(context)

    private val _isRunning = MutableStateFlow(false)
    val isRunning: StateFlow<Boolean> = _isRunning

    private val _advertisingRequested = MutableStateFlow(false)
    val advertisingRequested: StateFlow<Boolean> = _advertisingRequested

    private val _advertisingActive = MutableStateFlow(false)
    val advertisingActive: StateFlow<Boolean> = _advertisingActive

    private val _advertisingFailureReason = MutableStateFlow<String?>(null)
    val advertisingFailureReason: StateFlow<String?> = _advertisingFailureReason

    private val _discoveryRequested = MutableStateFlow(false)
    val discoveryRequested: StateFlow<Boolean> = _discoveryRequested

    private val _discoveryActive = MutableStateFlow(false)
    val discoveryActive: StateFlow<Boolean> = _discoveryActive

    private val _discoveryFailureReason = MutableStateFlow<String?>(null)
    val discoveryFailureReason: StateFlow<String?> = _discoveryFailureReason

    private val _lastSuccessfulDiscoveryUtc = MutableStateFlow<String?>(null)
    val lastSuccessfulDiscoveryUtc: StateFlow<String?> = _lastSuccessfulDiscoveryUtc

    private val _statusText = MutableStateFlow("Nearby P2P radio idle")
    val statusText: StateFlow<String> = _statusText

    private val _peers = MutableStateFlow<Map<String, PeerState>>(emptyMap())
    val peers: StateFlow<Map<String, PeerState>> = _peers

    private val _internetOnline = MutableStateFlow(syncClient.hasActiveInternet())
    val internetOnline: StateFlow<Boolean> = _internetOnline

    private val _diagnostics = MutableStateFlow<List<MeshDiagnosticEvent>>(emptyList())
    val diagnostics: StateFlow<List<MeshDiagnosticEvent>> = _diagnostics

    private val inFlightAckJobs = ConcurrentHashMap<String, Job>()
    private val connectingEndpoints = ConcurrentHashMap<String, Long>()
    private val fallbackConnectJobs = ConcurrentHashMap<String, Job>()
    private var retrySchedulerJob: Job? = null
    private var discoveryBackoffIndex = 0
    private var lastDiscoveryRefreshMs = 0L
    private var networkCallbackRegistered = false
    private var wasOnline = syncClient.hasActiveInternet()

    private fun recordDiag(stage: String, detail: String) {
        try {
            Log.d(LOG_TAG, "[$stage] $detail")
        } catch (_: Throwable) {
            // Safe on JVM unit tests where android.util.Log is unmocked
        }
        val ev = MeshDiagnosticEvent(
            timestampUtc = Instant.now().toString().take(19),
            stage = stage,
            detail = detail,
        )
        _diagnostics.value = (listOf(ev) + _diagnostics.value).take(MAX_DIAG_ENTRIES)
    }

    private val gatewayNetworkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
            val validated =
                caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
                    caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
            _internetOnline.value = validated
            if (validated && !wasOnline) {
                wasOnline = true
                recordDiag("INTERNET_RESTORED", "Validated internet detected; triggering automatic gateway sync.")
                scope.launch {
                    val dao = AegisDatabase.getInstance(context).aegisDao()
                    dao.rearmFailedForCloudRetry()
                    val outcome = syncClient.syncPendingBatch(manualTrigger = false)
                    recordDiag(
                        if (outcome.syncedCount > 0 || outcome.backendReachable) "BACKEND_SYNC_OK" else "BACKEND_SYNC_FAIL",
                        outcome.message,
                    )
                    val fetchedAlerts = syncClient.fetchAndStoreActiveAlerts()
                    if (fetchedAlerts > 0) {
                        forwardActiveAlertsToConnectedPeers()
                    }
                    if (outcome.syncedCount > 0) {
                        _statusText.value =
                            "Internet restored — backend accepted ${outcome.syncedCount} queued message(s)"
                    } else if (!outcome.backendReachable && outcome.hasRetryablePending) {
                        SyncWorker.enqueueWhenOnline(context, replaceExisting = true)
                        _statusText.value =
                            "Internet restored — queued for background cloud retry"
                    }
                }
            } else if (!validated) {
                wasOnline = false
            }
        }

        override fun onLost(network: Network) {
            val stillOnline = syncClient.hasActiveInternet()
            _internetOnline.value = stillOnline
            wasOnline = stillOnline
            if (!stillOnline) {
                recordDiag("INTERNET_LOST", "Switched to offline P2P relay mode.")
            }
        }
    }

    init {
        registerGatewayCallback()
    }

    private fun registerGatewayCallback() {
        if (networkCallbackRegistered) return
        try {
            val request = NetworkRequest.Builder()
                .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                .build()
            connectivityManager.registerNetworkCallback(request, gatewayNetworkCallback)
            networkCallbackRegistered = true
        } catch (_: Exception) {
            // Non-fatal; WorkManager remains registered as fallback
        }
    }

    private val payloadCallback = object : PayloadCallback() {
        override fun onPayloadReceived(endpointId: String, payload: Payload) {
            val bytes = payload.asBytes() ?: return
            val raw = String(bytes, StandardCharsets.UTF_8)
            recordDiag("PAYLOAD_RECEIVED", "Received ${bytes.size} bytes from endpoint $endpointId")
            scope.launch { handleIncomingWireFrame(endpointId, raw) }
        }

        override fun onPayloadTransferUpdate(endpointId: String, update: PayloadTransferUpdate) {
            // Byte payloads complete atomically
        }
    }

    private val connectionLifecycleCallback = object : ConnectionLifecycleCallback() {
        override fun onConnectionInitiated(endpointId: String, info: ConnectionInfo) {
            fallbackConnectJobs.remove(endpointId)?.cancel()
            recordDiag("CONNECTION_INITIATED", "Endpoint $endpointId (${info.endpointName}, incoming=${info.isIncomingConnection})")
            if (info.endpointName.startsWith("AEGIS:")) {
                // Record peerName immediately so inbound connections preserve real peer device ID
                val existing = _peers.value[endpointId]
                _peers.value = _peers.value + (
                    endpointId to PeerState(
                        endpointId = endpointId,
                        peerName = info.endpointName,
                        connected = existing?.connected == true,
                    )
                )
                connectingEndpoints[endpointId] = System.currentTimeMillis()
                connectionsClient.acceptConnection(endpointId, payloadCallback)
                    .addOnSuccessListener {
                        recordDiag("CONNECTION_ACCEPTED", "Accepted Nearby connection with $endpointId")
                    }
                    .addOnFailureListener { e ->
                        connectingEndpoints.remove(endpointId)
                        recordDiag("CONNECTION_FAILED", "acceptConnection failed for $endpointId: ${e.message}")
                    }
                _statusText.value = "Connecting to nearby AEGIS relay..."
            } else {
                recordDiag("CONNECTION_REJECTED", "Rejected non-AEGIS endpoint $endpointId")
                connectionsClient.rejectConnection(endpointId)
            }
        }

        override fun onConnectionResult(endpointId: String, result: ConnectionResolution) {
            connectingEndpoints.remove(endpointId)
            fallbackConnectJobs.remove(endpointId)?.cancel()
            val code = result.status.statusCode
            if (code == ConnectionsStatusCodes.STATUS_OK ||
                code == ConnectionsStatusCodes.STATUS_ALREADY_CONNECTED_TO_ENDPOINT
            ) {
                discoveryBackoffIndex = 0
                val existing = _peers.value[endpointId]
                _peers.value = _peers.value + (
                    endpointId to PeerState(
                        endpointId = endpointId,
                        peerName = existing?.peerName ?: endpointId,
                        connected = true,
                    )
                )
                val activeCount = _peers.value.values.count { it.connected }
                recordDiag("CONNECTION_ESTABLISHED", "Connected to $endpointId ($activeCount active peer(s))")
                _statusText.value = "Nearby relay active ($activeCount peer(s) connected)"
                scope.launch {
                    // Always exchange pending offline SOS & signed alerts immediately on link-up
                    forwardPendingToPeer(endpointId, forceNow = true)
                    forwardActiveAlertsToPeer(endpointId)
                    // If this phone also has internet, act as a gateway without blocking P2P
                    if (syncClient.hasActiveInternet()) {
                        syncClient.syncPendingBatch(manualTrigger = false)
                        syncClient.fetchAndStoreActiveAlerts()
                    }
                }
            } else {
                recordDiag("CONNECTION_FAILED", "Connection failed for $endpointId (statusCode=$code)")
                _statusText.value = "Nearby peer retry pending (code $code)"
                // Re-arm discovery cleanly after a failed handshake
                if (_isRunning.value) {
                    scope.launch {
                        delay(2_500L)
                        if (_isRunning.value && _peers.value.values.none { it.connected }) {
                            refreshDiscoveryCleanly()
                        }
                    }
                }
            }
        }

        override fun onDisconnected(endpointId: String) {
            connectingEndpoints.remove(endpointId)
            fallbackConnectJobs.remove(endpointId)?.cancel()
            _peers.value = _peers.value - endpointId
            val activeCount = _peers.value.values.count { it.connected }
            recordDiag("PEER_DISCONNECTED", "Endpoint $endpointId disconnected ($activeCount remaining)")
            _statusText.value = "Nearby relay active ($activeCount peer(s) connected)"
            if (_isRunning.value) {
                discoveryBackoffIndex = 0
                scope.launch {
                    delay(2_000L)
                    if (_isRunning.value) {
                        refreshDiscoveryCleanly()
                    }
                }
            }
        }
    }

    private val discoveryCallback = object : EndpointDiscoveryCallback() {
        override fun onEndpointFound(endpointId: String, info: DiscoveredEndpointInfo) {
            if (!info.endpointName.startsWith("AEGIS:")) return
            if (info.endpointName == localEndpointName) return

            discoveryBackoffIndex = 0
            val alreadyConnectedToPeer = _peers.value.values.any {
                it.connected && (it.endpointId == endpointId || it.peerName == info.endpointName)
            }
            if (alreadyConnectedToPeer) return

            val existingAttemptMs = connectingEndpoints[endpointId]
            if (existingAttemptMs != null && System.currentTimeMillis() - existingAttemptMs < 15_000L) {
                return
            }

            _peers.value = _peers.value + (
                endpointId to PeerState(endpointId, info.endpointName, connected = false)
            )
            recordDiag("ENDPOINT_FOUND", "Discovered AEGIS peer $endpointId")

            // Deterministic tie-breaker to prevent simultaneous mutual requestConnection() collision:
            // Lexicographically smaller endpointName initiates immediately; larger waits 3s as fallback.
            if (shouldInitiateImmediately(localEndpointName, info.endpointName)) {
                initiateConnection(endpointId)
            } else {
                fallbackConnectJobs.remove(endpointId)?.cancel()
                fallbackConnectJobs[endpointId] = scope.launch {
                    delay(TIE_BREAKER_FALLBACK_MS)
                    fallbackConnectJobs.remove(endpointId)
                    val stillUnconnected = _peers.value[endpointId]?.connected != true &&
                        !connectingEndpoints.containsKey(endpointId)
                    if (_isRunning.value && stillUnconnected) {
                        initiateConnection(endpointId)
                    }
                }
            }
        }

        override fun onEndpointLost(endpointId: String) {
            fallbackConnectJobs.remove(endpointId)?.cancel()
            connectingEndpoints.remove(endpointId)
            val existing = _peers.value[endpointId]
            if (existing?.connected != true) {
                _peers.value = _peers.value - endpointId
            }
        }
    }

    private fun initiateConnection(endpointId: String) {
        if (connectingEndpoints.containsKey(endpointId)) return
        connectingEndpoints[endpointId] = System.currentTimeMillis()
        _statusText.value = "Connecting to nearby AEGIS relay..."
        try {
            connectionsClient.requestConnection(
                localEndpointName,
                endpointId,
                connectionLifecycleCallback,
            ).addOnFailureListener { e ->
                connectingEndpoints.remove(endpointId)
                recordDiag("CONNECTION_FAILED", "requestConnection failed for $endpointId: ${e.message}")
            }
        } catch (se: SecurityException) {
            connectingEndpoints.remove(endpointId)
            recordDiag("CONNECTION_FAILED", "Missing Nearby permission: ${se.message}")
        }
    }

    fun startMeshRadio() {
        registerGatewayCallback()
        val missing = NearbyPermissionHelper.missingRequiredNearbyPermissions { perm ->
            ContextCompat.checkSelfPermission(context, perm) == PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            _advertisingActive.value = false
            _discoveryActive.value = false
            _isRunning.value = false
            val reason = if (missing.contains(android.Manifest.permission.ACCESS_COARSE_LOCATION)) {
                "Discovery blocked: Coarse location permission required"
            } else {
                "Missing permissions: ${missing.joinToString(", ") { NearbyPermissionHelper.friendlyPermissionName(it) }}"
            }
            _discoveryFailureReason.value = reason
            _statusText.value = reason
            recordDiag("PERMISSIONS_MISSING", reason)
            return
        }
        if (_isRunning.value && _advertisingActive.value && _discoveryActive.value) return
        _isRunning.value = true
        discoveryBackoffIndex = 0
        ensureAdvertisingStarted()
        ensureDiscoveryStarted()
        startRetryLoop()
    }

    private fun ensureAdvertisingStarted() {
        if (_advertisingActive.value) return
        _advertisingRequested.value = true
        val advOptions = AdvertisingOptions.Builder().setStrategy(strategy).build()
        try {
            connectionsClient
                .startAdvertising(localEndpointName, serviceId, connectionLifecycleCallback, advOptions)
                .addOnSuccessListener {
                    _advertisingActive.value = true
                    _advertisingFailureReason.value = null
                    _isRunning.value = true
                    recordDiag("ADVERTISING_STARTED", "Advertising $serviceId (P2P_CLUSTER)")
                    if (_discoveryActive.value) {
                        _statusText.value = "Nearby relay active — searching for peers..."
                    }
                }
                .addOnFailureListener { e ->
                    if (e.message?.contains("ALREADY_ADVERTISING", ignoreCase = true) == true) {
                        _advertisingActive.value = true
                        _advertisingFailureReason.value = null
                    } else {
                        _advertisingActive.value = false
                        val friendly = NearbyPermissionHelper.formatDiscoveryFailureReason(e.message)
                        _advertisingFailureReason.value = friendly
                        recordDiag("ADVERTISING_FAILED", e.message ?: "Bluetooth/Wi-Fi unavailable")
                        _statusText.value = friendly
                    }
                }
        } catch (se: SecurityException) {
            _advertisingActive.value = false
            val friendly = NearbyPermissionHelper.formatDiscoveryFailureReason(se.message)
            _advertisingFailureReason.value = friendly
            recordDiag("ADVERTISING_FAILED", "Permission denied: ${se.message}")
        }
    }

    private fun ensureDiscoveryStarted() {
        if (_discoveryActive.value) return
        _discoveryRequested.value = true
        val discOptions = DiscoveryOptions.Builder().setStrategy(strategy).build()
        lastDiscoveryRefreshMs = System.currentTimeMillis()
        try {
            connectionsClient
                .startDiscovery(serviceId, discoveryCallback, discOptions)
                .addOnSuccessListener {
                    _discoveryActive.value = true
                    _discoveryFailureReason.value = null
                    _lastSuccessfulDiscoveryUtc.value = Instant.now().toString().take(19)
                    _isRunning.value = true
                    recordDiag("DISCOVERY_STARTED", "Discovering $serviceId (P2P_CLUSTER)")
                    if (_advertisingActive.value) {
                        _statusText.value = "Nearby relay active — searching for peers..."
                    }
                }
                .addOnFailureListener { e ->
                    if (e.message?.contains("ALREADY_DISCOVERING", ignoreCase = true) == true) {
                        _discoveryActive.value = true
                        _discoveryFailureReason.value = null
                    } else {
                        // NEVER report discoveryActive=true when SDK rejected discovery
                        _discoveryActive.value = false
                        val friendly = NearbyPermissionHelper.formatDiscoveryFailureReason(e.message)
                        _discoveryFailureReason.value = friendly
                        _statusText.value = friendly
                        recordDiag("DISCOVERY_FAILED", e.message ?: "Nearby discovery unavailable")
                    }
                }
        } catch (se: SecurityException) {
            _discoveryActive.value = false
            val friendly = NearbyPermissionHelper.formatDiscoveryFailureReason(se.message)
            _discoveryFailureReason.value = friendly
            _statusText.value = friendly
            recordDiag("DISCOVERY_FAILED", "Permission denied: ${se.message}")
        }
    }

    private suspend fun refreshDiscoveryCleanly() {
        try {
            connectionsClient.stopDiscovery()
        } catch (_: Exception) {
        }
        _discoveryActive.value = false
        delay(400L)
        if (_isRunning.value) {
            ensureAdvertisingStarted()
            ensureDiscoveryStarted()
        }
    }

    private fun startRetryLoop() {
        if (retrySchedulerJob?.isActive == true) return
        retrySchedulerJob = scope.launch {
            while (isActive) {
                delay(5_000L)
                if (!_isRunning.value) continue

                // Automatically heal either half of Nearby radio if it stopped
                if (!_advertisingActive.value) ensureAdvertisingStarted()
                if (!_discoveryActive.value) ensureDiscoveryStarted()

                val dao = AegisDatabase.getInstance(context).aegisDao()
                val pending = dao.getEligibleForPeerRelay()
                val activeAlerts = dao.getActiveAlertsForRelay()
                if (pending.isEmpty() && activeAlerts.isEmpty()) continue

                val nowMs = System.currentTimeMillis()
                val connectedIds = _peers.value.values.filter { it.connected }.map { it.endpointId }

                if (connectedIds.isEmpty()) {
                    for (item in pending) {
                        if (item.deliveryStatus == DeliveryStatus.SAVED_LOCAL) {
                            dao.updateDeliveryStatus(
                                messageId = item.messageId,
                                status = DeliveryStatus.SEARCHING_FOR_PEERS,
                                error = null,
                            )
                        }
                    }
                    // Battery-conscious discovery refresh: 20s -> 40s -> 60s -> 120s
                    val waitMs = DISCOVERY_BACKOFF_MS[
                        discoveryBackoffIndex.coerceIn(0, DISCOVERY_BACKOFF_MS.lastIndex)
                    ]
                    if (nowMs - lastDiscoveryRefreshMs >= waitMs) {
                        refreshDiscoveryCleanly()
                        if (discoveryBackoffIndex < DISCOVERY_BACKOFF_MS.lastIndex) {
                            discoveryBackoffIndex++
                        }
                    }
                } else {
                    connectedIds.forEach { forwardPendingToPeer(it, forceNow = false) }
                }
            }
        }
    }

    fun stopMeshRadio() {
        retrySchedulerJob?.cancel()
        retrySchedulerJob = null
        inFlightAckJobs.values.forEach { it.cancel() }
        inFlightAckJobs.clear()
        fallbackConnectJobs.values.forEach { it.cancel() }
        fallbackConnectJobs.clear()
        connectingEndpoints.clear()
        try {
            connectionsClient.stopAdvertising()
            connectionsClient.stopDiscovery()
            connectionsClient.stopAllEndpoints()
        } catch (_: Exception) {
        }
        _advertisingRequested.value = false
        _advertisingActive.value = false
        _discoveryRequested.value = false
        _discoveryActive.value = false
        _isRunning.value = false
        _peers.value = emptyMap()
        _statusText.value = "Nearby P2P radio stopped"
        recordDiag("RADIO_STOPPED", "Stopped advertising, discovery, and peer endpoints.")
    }

    fun onNewSosQueued() {
        discoveryBackoffIndex = 0
        if (_isRunning.value) {
            triggerForwardToConnectedPeers()
            if (_peers.value.values.none { it.connected }) {
                scope.launch { refreshDiscoveryCleanly() }
            }
        }
    }

    fun triggerForwardToConnectedPeers() {
        val connectedIds = _peers.value.values.filter { it.connected }.map { it.endpointId }
        if (connectedIds.isEmpty()) {
            if (_isRunning.value) {
                _statusText.value = "No peer connected yet — searching automatically..."
            }
            return
        }
        scope.launch {
            connectedIds.forEach {
                forwardPendingToPeer(it, forceNow = true)
                forwardActiveAlertsToPeer(it)
            }
            if (syncClient.hasActiveInternet()) {
                syncClient.syncPendingBatch(manualTrigger = false)
            }
        }
    }

    fun forwardActiveAlertsToConnectedPeers() {
        val connectedIds = _peers.value.values.filter { it.connected }.map { it.endpointId }
        if (connectedIds.isEmpty()) return
        scope.launch {
            connectedIds.forEach { forwardActiveAlertsToPeer(it) }
        }
    }

    private suspend fun forwardActiveAlertsToPeer(endpointId: String) {
        val dao = AegisDatabase.getInstance(context).aegisDao()
        val peerName = _peers.value[endpointId]?.peerName?.removePrefix("AEGIS:") ?: endpointId
        val pubKey = AegisPreferences.getAlertPublicKeySpki(context)
        val activeAlerts = dao.getActiveAlertsForRelay()
        for (alert in activeAlerts) {
            val env = alert.toAlertEnvelope()
            if (env.isExpired()) {
                dao.updateAlertStatus(alert.alertId, AlertDeliveryStatus.ALERT_EXPIRED)
                continue
            }
            if (!env.canForwardTo(peerName, pubKey)) continue
            val wireBytes = env.toWireJson().toByteArray(StandardCharsets.UTF_8)
            connectionsClient.sendPayload(endpointId, Payload.fromBytes(wireBytes))
            dao.updateAlertStatus(alert.alertId, AlertDeliveryStatus.ALERT_FORWARDED)
            recordDiag("MESSAGE_FORWARDED", "Forwarded verified alert ${alert.alertId.take(8)} to $endpointId")
            syncClient.postAlertReceipt(
                alertId = alert.alertId,
                eventType = AlertDeliveryStatus.ALERT_FORWARDED,
                hopCount = env.hopCount,
                viaPeerDeviceId = peerName,
                detail = "Forwarded ECDSA-verified alert via Nearby Connections.",
            )
        }
    }

    private suspend fun forwardPendingToPeer(endpointId: String, forceNow: Boolean) {
        val dao = AegisDatabase.getInstance(context).aegisDao()
        val peerName = _peers.value[endpointId]?.peerName?.removePrefix("AEGIS:") ?: endpointId
        val pending = dao.getEligibleForPeerRelay()
        val nowMs = System.currentTimeMillis()

        for (item in pending) {
            if (item.peerAckReceived) continue
            if (!forceNow && item.nextRetryEpochMs != null && nowMs < item.nextRetryEpochMs) {
                continue
            }
            if (inFlightAckJobs.containsKey(item.messageId)) continue

            val env = item.toEnvelope()
            if (env.isExpired()) {
                dao.updateDeliveryStatus(
                    messageId = item.messageId,
                    status = DeliveryStatus.EXPIRED,
                    error = "Envelope expired before relay",
                )
                continue
            }
            if (!env.canForwardTo(peerName)) continue

            dao.recordAttempt(item.messageId, nowMs)
            val wireBytes = env.toWireJson().toByteArray(StandardCharsets.UTF_8)

            val ackWatchdog = scope.launch {
                delay(ACK_TIMEOUT_MS)
                inFlightAckJobs.remove(item.messageId)
                val latest = dao.getMessageById(item.messageId) ?: return@launch
                if (latest.peerAckReceived || latest.deliveryStatus == DeliveryStatus.SYNCED_SERVER) {
                    return@launch
                }
                val nextAttempt = latest.retryCount + 1
                val (nextStatus, delayMs) = nextPeerRetryState(nextAttempt)
                dao.recordRetryFailure(
                    messageId = item.messageId,
                    status = nextStatus,
                    error = "No RELAY_ACK within ${ACK_TIMEOUT_MS / 1000}s",
                    nextRetryEpochMs = delayMs?.let { System.currentTimeMillis() + it },
                )
                recordDiag("ACK_TIMEOUT", "No RELAY_ACK for ${item.messageId.take(8)}; retry #$nextAttempt")
            }
            inFlightAckJobs[item.messageId] = ackWatchdog

            connectionsClient
                .sendPayload(endpointId, Payload.fromBytes(wireBytes))
                .addOnSuccessListener {
                    recordDiag("MESSAGE_FORWARDED", "Sent envelope ${item.messageId.take(8)} (${wireBytes.size}B) to $endpointId")
                }
                .addOnFailureListener { err ->
                    inFlightAckJobs.remove(item.messageId)?.cancel()
                    recordDiag("FORWARD_FAILED", "sendPayload failed for ${item.messageId.take(8)}: ${err.message}")
                    scope.launch {
                        val latest = dao.getMessageById(item.messageId) ?: return@launch
                        val nextAttempt = latest.retryCount + 1
                        val (nextStatus, delayMs) = nextPeerRetryState(nextAttempt)
                        dao.recordRetryFailure(
                            messageId = item.messageId,
                            status = nextStatus,
                            error = "Nearby send failed: ${err.message ?: "radio error"}",
                            nextRetryEpochMs = delayMs?.let { System.currentTimeMillis() + it },
                        )
                    }
                }
        }
    }

    private suspend fun handleIncomingWireFrame(endpointId: String, raw: String) {
        val dao = AegisDatabase.getInstance(context).aegisDao()
        val json = try {
            JSONObject(raw)
        } catch (_: Exception) {
            return
        }
        val frameType = json.optString("frame_type")

        if (frameType == "RELAY_ACK") {
            val msgId = json.optString("message_id")
            val ackPeer = json.optString("receiver_device_id").ifBlank {
                _peers.value[endpointId]?.peerName?.removePrefix("AEGIS:") ?: endpointId
            }
            if (msgId.isNotBlank()) {
                inFlightAckJobs.remove(msgId)?.cancel()
                dao.markPeerAckReceived(msgId, ackPeer)
                recordDiag("ACK_RECEIVED", "Peer RELAY_ACK received for ${msgId.take(8)} from $endpointId")
                _statusText.value = "Peer confirmed receipt of ${msgId.take(8)}"
            }
            return
        }

        if (frameType == "ALERT_ACK") {
            val alertId = json.optString("alert_id")
            val ackPeer = json.optString("receiver_device_id").ifBlank {
                _peers.value[endpointId]?.peerName?.removePrefix("AEGIS:") ?: endpointId
            }
            if (alertId.isNotBlank()) {
                dao.incrementAlertPeerAck(alertId)
                recordDiag("ACK_RECEIVED", "Peer ALERT_ACK received for ${alertId.take(8)}")
                syncClient.postAlertReceipt(
                    alertId = alertId,
                    eventType = AlertDeliveryStatus.ALERT_ACK_RECEIVED,
                    viaPeerDeviceId = ackPeer,
                    detail = "Peer acknowledged receipt of offline alert.",
                )
            }
            return
        }

        if (frameType == "ALERT_ENVELOPE") {
            val incomingAlert = AegisAlertEnvelope.fromWireJson(raw) ?: return
            if (incomingAlert.isExpired()) return
            val pubKey = AegisPreferences.getAlertPublicKeySpki(context)
            if (!incomingAlert.verifyCryptographicSignature(pubKey)) {
                recordDiag("ALERT_REJECTED", "Rejected unverified/tampered alert ${incomingAlert.alertId.take(8)}")
                return
            }
            if (dao.hasAlert(incomingAlert.alertId)) {
                val ack = AegisAlertEnvelope.buildAlertAckJson(incomingAlert.alertId, localDeviceId)
                connectionsClient.sendPayload(endpointId, Payload.fromBytes(ack.toByteArray(StandardCharsets.UTF_8)))
                recordDiag("ACK_SENT", "Re-sent ALERT_ACK for duplicate ${incomingAlert.alertId.take(8)}")
                return
            }

            val relayedAlert = incomingAlert.withRelayHop(localDeviceId)
            dao.upsertAlert(
                AlertEntity(
                    alertId = relayedAlert.alertId,
                    title = relayedAlert.title,
                    description = relayedAlert.description,
                    hazardType = relayedAlert.hazardType,
                    severity = relayedAlert.severity,
                    recordClassification = relayedAlert.recordClassification,
                    affectedArea = relayedAlert.affectedArea,
                    regionCode = relayedAlert.regionCode,
                    sourceName = relayedAlert.sourceName,
                    effectiveFromUtc = relayedAlert.effectiveFromUtc,
                    effectiveUntilUtc = relayedAlert.effectiveUntilUtc,
                    hopCount = relayedAlert.hopCount,
                    ttlHops = relayedAlert.ttlHops,
                    hopTraceCsv = relayedAlert.hopTrace.joinToString(","),
                    signatureHmac = relayedAlert.signatureHmac,
                    signatureEcdsa = relayedAlert.signatureEcdsa,
                    cryptographicallyVerified = true,
                    deliveryStatus = AlertDeliveryStatus.ALERT_PEER_RECEIVED,
                    sourceChannel = "NEARBY_PEER",
                )
            )
            recordDiag("PAYLOAD_PERSISTED", "Stored verified offline alert ${relayedAlert.alertId.take(8)}")
            AlertNotificationHelper.notifyNewAlert(
                context = context,
                alertId = relayedAlert.alertId,
                title = relayedAlert.title,
                severity = relayedAlert.severity,
                description = relayedAlert.description,
                viaNearbyPeer = true,
                alreadyStoredInRoom = false,
                isExpired = relayedAlert.isExpired(),
            )
            val ack = AegisAlertEnvelope.buildAlertAckJson(relayedAlert.alertId, localDeviceId)
            connectionsClient.sendPayload(endpointId, Payload.fromBytes(ack.toByteArray(StandardCharsets.UTF_8)))
            recordDiag("ACK_SENT", "Sent ALERT_ACK for ${relayedAlert.alertId.take(8)}")

            val otherPeers = _peers.value.values
                .filter { it.connected && it.endpointId != endpointId }
                .map { it.endpointId }
            if (otherPeers.isNotEmpty() && relayedAlert.hopCount < relayedAlert.ttlHops) {
                otherPeers.forEach { forwardActiveAlertsToPeer(it) }
            }
            return
        }

        if (frameType == "ENVELOPE") {
            val incoming = AegisEnvelope.fromWireJson(raw) ?: return
            if (dao.hasSeen(incoming.messageId) || incoming.isExpired()) {
                val ack = AegisEnvelope.buildRelayAckJson(incoming.messageId, localDeviceId)
                connectionsClient.sendPayload(endpointId, Payload.fromBytes(ack.toByteArray(StandardCharsets.UTF_8)))
                recordDiag("ACK_SENT", "Re-sent idempotent RELAY_ACK for ${incoming.messageId.take(8)}")
                return
            }

            // 1. Persist locally FIRST (before sending RELAY_ACK) with signed relay-hop metadata
            val prevPeer = _peers.value[endpointId]?.peerName?.removePrefix("AEGIS:") ?: ""
            val relayed = incoming.withRelayHop(
                relayDeviceId = localDeviceId,
                previousHop = prevPeer,
                relaySignatureProvider = { canonicalHop ->
                    DeviceIdentityCrypto.signCanonical(canonicalHop)
                },
            )
            dao.markSeen(SeenMessageEntity(messageId = relayed.messageId))
            dao.upsertOutbox(relayed.toOutboxEntity(DeliveryStatus.PEER_RECEIVED))
            recordDiag("PAYLOAD_PERSISTED", "Persisted relayed envelope ${relayed.messageId.take(8)} (hop ${relayed.hopCount}/${relayed.ttlHops})")

            val ack = AegisEnvelope.buildRelayAckJson(relayed.messageId, localDeviceId)
            connectionsClient.sendPayload(endpointId, Payload.fromBytes(ack.toByteArray(StandardCharsets.UTF_8)))
            recordDiag("ACK_SENT", "Sent RELAY_ACK for ${relayed.messageId.take(8)} to $endpointId")

            // 2. Dynamic Gateway Check FIRST: if internet is validated, attempt backend cloud sync
            var syncedToCloud = false
            if (syncClient.hasActiveInternet()) {
                dao.updateDeliveryStatus(relayed.messageId, DeliveryStatus.QUEUED_FOR_CLOUD)
                val outcome = syncClient.syncPendingBatch(manualTrigger = false)
                syncedToCloud =
                    outcome.backendReachable &&
                        dao.getDeliveryStatus(relayed.messageId) == DeliveryStatus.SYNCED_SERVER
                recordDiag(
                    if (syncedToCloud) "BACKEND_SYNC_OK" else "BACKEND_SYNC_FAIL",
                    "Gateway sync for ${relayed.messageId.take(8)}: ${outcome.message}",
                )
            }

            if (syncedToCloud) {
                _statusText.value = "Gateway synced relayed message ${relayed.messageId.take(8)} to server"
                return
            }

            // 3. Offline OR backend unreachable -> enqueue WorkManager retry & forward to other peers
            SyncWorker.enqueueWhenOnline(context, replaceExisting = false)
            val otherPeers = _peers.value.values
                .filter { it.connected && it.endpointId != endpointId }
                .map { it.endpointId }

            if (otherPeers.isNotEmpty() && relayed.hopCount < relayed.ttlHops) {
                otherPeers.forEach { forwardPendingToPeer(it, forceNow = true) }
            }
        }
    }

    companion object {
        private const val LOG_TAG = "AEGIS_P2P"
        private const val MAX_DIAG_ENTRIES = 40
        const val TIE_BREAKER_FALLBACK_MS = 3_000L
        const val ACK_TIMEOUT_MS = 15_000L
        const val MAX_PEER_RETRIES = 6
        val DISCOVERY_BACKOFF_MS = longArrayOf(20_000L, 40_000L, 60_000L, 120_000L)
        val PEER_RETRY_BACKOFF_MS = longArrayOf(
            15_000L,
            30_000L,
            60_000L,
            120_000L,
            240_000L,
            300_000L,
        )

        /** Deterministic tie-breaker: only the smaller endpointName initiates immediately. */
        fun shouldInitiateImmediately(localName: String, remoteName: String): Boolean {
            return localName.compareTo(remoteName) < 0
        }

        @Volatile
        private var INSTANCE: NearbyRelayManager? = null

        fun getInstance(context: Context): NearbyRelayManager {
            return INSTANCE ?: synchronized(this) {
                INSTANCE ?: NearbyRelayManager(context.applicationContext).also { INSTANCE = it }
            }
        }

        fun nextPeerRetryState(attemptNumber: Int): Pair<String, Long?> {
            if (attemptNumber >= MAX_PEER_RETRIES) {
                return DeliveryStatus.DELIVERY_FAILED to null
            }
            val delayMs = PEER_RETRY_BACKOFF_MS[
                (attemptNumber - 1).coerceIn(0, PEER_RETRY_BACKOFF_MS.lastIndex)
            ]
            return DeliveryStatus.RETRY_PENDING to delayMs
        }
    }
}
