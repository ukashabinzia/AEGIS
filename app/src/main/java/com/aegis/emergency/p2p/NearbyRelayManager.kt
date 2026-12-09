package com.aegis.emergency.p2p

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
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
import java.util.concurrent.ConcurrentHashMap

data class PeerState(
    val endpointId: String,
    val peerName: String,
    val connected: Boolean,
)

/**
 * Genuine Google Nearby Connections (Strategy.P2P_CLUSTER) manager implementing the
 * shared AEGIS-DTN-1.0 Dynamic Gateway-First Routing Policy with bounded retry/backoff:
 *
 *  - Discovery Retry Policy (battery-conscious):
 *      Restarts/refreshes discovery when pending unsynced messages exist and no peer is
 *      connected, backing off 20s -> 40s -> 60s -> 120s (capped at 120s).
 *  - Peer Delivery & ACK Timeout Policy:
 *      A message is NEVER marked delivered merely because sendPayload() was invoked.
 *      A genuine RELAY_ACK from the receiving peer is required within 15 seconds.
 *      Failed/un-acked transmissions retry with bounded backoff:
 *      15s -> 30s -> 60s -> 120s -> 240s -> 300s (max 6 automatic peer retries).
 *      Messages exceeding the cap transition to DELIVERY_FAILED and are NEVER discarded.
 *  - Dynamic Gateway-First Routing:
 *      On receiving an ENVELOPE, persist locally (PEER_RECEIVED) and emit RELAY_ACK.
 *      If internet is validated, attempt backend cloud sync first; if accepted
 *      (SYNCED_SERVER), halt further peer forwarding. If offline or backend unreachable,
 *      retain as QUEUED_FOR_CLOUD / RETRY_PENDING, enqueue WorkManager, and fall back to
 *      forwarding to other connected unseen peers while hopCount < ttlHops.
 */
class NearbyRelayManager private constructor(private val context: Context) {
    private val serviceId = "com.aegis.emergency.dtn.v1"
    private val strategy = Strategy.P2P_CLUSTER
    private val connectionsClient = Nearby.getConnectionsClient(context)
    private val connectivityManager =
        context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val localDeviceId = AegisPreferences.getOrCreateDeviceId(context)
    private val syncClient = BackendSyncClient(context)

    private val _isRunning = MutableStateFlow(false)
    val isRunning: StateFlow<Boolean> = _isRunning

    private val _statusText = MutableStateFlow("Nearby P2P radio idle")
    val statusText: StateFlow<String> = _statusText

    private val _peers = MutableStateFlow<Map<String, PeerState>>(emptyMap())
    val peers: StateFlow<Map<String, PeerState>> = _peers

    private val _internetOnline = MutableStateFlow(syncClient.hasActiveInternet())
    val internetOnline: StateFlow<Boolean> = _internetOnline

    private val inFlightAckJobs = ConcurrentHashMap<String, Job>()
    private var retrySchedulerJob: Job? = null
    private var discoveryBackoffIndex = 0
    private var lastDiscoveryRefreshMs = 0L
    private var networkCallbackRegistered = false
    private var wasOnline = syncClient.hasActiveInternet()

    private val gatewayNetworkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
            val validated =
                caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
                    caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
            _internetOnline.value = validated
            if (validated && !wasOnline) {
                wasOnline = true
                scope.launch {
                    val dao = AegisDatabase.getInstance(context).aegisDao()
                    dao.rearmFailedForCloudRetry()
                    val outcome = syncClient.syncPendingBatch(manualTrigger = false)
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
                            "Internet restored but backend unreachable — retained as QUEUED_FOR_CLOUD"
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
            scope.launch { handleIncomingWireFrame(endpointId, raw) }
        }

        override fun onPayloadTransferUpdate(endpointId: String, update: PayloadTransferUpdate) {
            // Byte payloads complete atomically
        }
    }

    private val connectionLifecycleCallback = object : ConnectionLifecycleCallback() {
        override fun onConnectionInitiated(endpointId: String, info: ConnectionInfo) {
            if (info.endpointName.startsWith("AEGIS:")) {
                connectionsClient.acceptConnection(endpointId, payloadCallback)
                _statusText.value = "Authenticating peer ${info.endpointName}..."
            } else {
                connectionsClient.rejectConnection(endpointId)
            }
        }

        override fun onConnectionResult(endpointId: String, result: ConnectionResolution) {
            if (result.status.statusCode == ConnectionsStatusCodes.STATUS_OK) {
                discoveryBackoffIndex = 0
                val existing = _peers.value[endpointId]
                _peers.value = _peers.value + (
                    endpointId to PeerState(
                        endpointId = endpointId,
                        peerName = existing?.peerName ?: endpointId,
                        connected = true,
                    )
                )
                _statusText.value =
                    "Connected to ${existing?.peerName ?: endpointId} (${_peers.value.values.count { it.connected }} active)"
                scope.launch {
                    if (syncClient.hasActiveInternet()) {
                        syncClient.syncPendingBatch(manualTrigger = false)
                        syncClient.fetchAndStoreActiveAlerts()
                    }
                    forwardPendingToPeer(endpointId, forceNow = true)
                    forwardActiveAlertsToPeer(endpointId)
                }
            } else {
                _statusText.value = "Peer connection failed (code ${result.status.statusCode})"
            }
        }

        override fun onDisconnected(endpointId: String) {
            _peers.value = _peers.value - endpointId
            _statusText.value = "Nearby peer disconnected (${_peers.value.values.count { it.connected }} active)"
            // Automatically re-arm discovery to reconnect or find alternative nearby peers
            if (_isRunning.value) {
                discoveryBackoffIndex = 0
                scope.launch {
                    delay(2_000L)
                    if (_isRunning.value) {
                        startAdvertisingAndDiscovery(isRefresh = true)
                    }
                }
            }
        }
    }

    private val discoveryCallback = object : EndpointDiscoveryCallback() {
        override fun onEndpointFound(endpointId: String, info: DiscoveredEndpointInfo) {
            if (!info.endpointName.startsWith("AEGIS:")) return
            discoveryBackoffIndex = 0
            _peers.value = _peers.value + (
                endpointId to PeerState(endpointId, info.endpointName, connected = false)
            )
            _statusText.value = "Discovered ${info.endpointName} — requesting connection..."
            connectionsClient.requestConnection(
                "AEGIS:$localDeviceId",
                endpointId,
                connectionLifecycleCallback,
            )
        }

        override fun onEndpointLost(endpointId: String) {
            _peers.value = _peers.value - endpointId
        }
    }

    fun startMeshRadio() {
        if (_isRunning.value) return
        registerGatewayCallback()
        discoveryBackoffIndex = 0
        startAdvertisingAndDiscovery(isRefresh = false)
        startRetryLoop()
    }

    private fun startAdvertisingAndDiscovery(isRefresh: Boolean) {
        val advOptions = AdvertisingOptions.Builder().setStrategy(strategy).build()
        val discOptions = DiscoveryOptions.Builder().setStrategy(strategy).build()
        lastDiscoveryRefreshMs = System.currentTimeMillis()

        if (!isRefresh) {
            connectionsClient
                .startAdvertising("AEGIS:$localDeviceId", serviceId, connectionLifecycleCallback, advOptions)
                .addOnSuccessListener {
                    _isRunning.value = true
                    _statusText.value = "Advertising & searching for nearby AEGIS peers..."
                }
                .addOnFailureListener { e ->
                    _statusText.value = "Advertising unavailable: ${e.message ?: "enable Bluetooth & Wi-Fi"}"
                }
        } else {
            connectionsClient.stopDiscovery()
        }

        connectionsClient
            .startDiscovery(serviceId, discoveryCallback, discOptions)
            .addOnSuccessListener {
                _isRunning.value = true
                if (isRefresh) {
                    _statusText.value = "Refreshed peer discovery (backoff ${currentDiscoveryIntervalSec()}s)..."
                }
            }
            .addOnFailureListener { e ->
                _statusText.value = "Discovery retry pending: ${e.message ?: "check Nearby permissions"}"
            }
    }

    private fun currentDiscoveryIntervalSec(): Long {
        val idx = discoveryBackoffIndex.coerceIn(0, DISCOVERY_BACKOFF_MS.lastIndex)
        return DISCOVERY_BACKOFF_MS[idx] / 1000L
    }

    private fun startRetryLoop() {
        retrySchedulerJob?.cancel()
        retrySchedulerJob = scope.launch {
            while (isActive) {
                delay(5_000L)
                if (!_isRunning.value) continue

                val dao = AegisDatabase.getInstance(context).aegisDao()
                val pending = dao.getEligibleForPeerRelay()
                if (pending.isEmpty()) continue

                val nowMs = System.currentTimeMillis()
                val connectedIds = _peers.value.values.filter { it.connected }.map { it.endpointId }

                if (connectedIds.isEmpty()) {
                    // Mark newly saved local messages as actively searching for peers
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
                        startAdvertisingAndDiscovery(isRefresh = true)
                        if (discoveryBackoffIndex < DISCOVERY_BACKOFF_MS.lastIndex) {
                            discoveryBackoffIndex++
                        }
                    }
                } else {
                    // Attempt due peer retries for connected peers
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
        connectionsClient.stopAdvertising()
        connectionsClient.stopDiscovery()
        connectionsClient.stopAllEndpoints()
        _isRunning.value = false
        _peers.value = emptyMap()
        _statusText.value = "Nearby P2P radio stopped"
    }

    fun onNewSosQueued() {
        discoveryBackoffIndex = 0
        if (_isRunning.value) {
            triggerForwardToConnectedPeers()
        }
    }

    fun triggerForwardToConnectedPeers() {
        val connectedIds = _peers.value.values.filter { it.connected }.map { it.endpointId }
        if (connectedIds.isEmpty()) {
            if (_isRunning.value) {
                _statusText.value = "No peer connected yet — searching for nearby AEGIS devices..."
            }
            return
        }
        scope.launch {
            if (syncClient.hasActiveInternet()) {
                syncClient.syncPendingBatch(manualTrigger = false)
            }
            connectedIds.forEach {
                forwardPendingToPeer(it, forceNow = true)
                forwardActiveAlertsToPeer(it)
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
            syncClient.postAlertReceipt(
                alertId = alert.alertId,
                eventType = AlertDeliveryStatus.ALERT_FORWARDED,
                hopCount = env.hopCount,
                viaPeerDeviceId = peerName,
                detail = "Forwarded ECDSA-verified alert via Nearby Connections to $peerName.",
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

            // Start ACK timeout watchdog: a message is NOT marked delivered until RELAY_ACK arrives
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
                    error = "No RELAY_ACK from $peerName within ${ACK_TIMEOUT_MS / 1000}s",
                    nextRetryEpochMs = delayMs?.let { System.currentTimeMillis() + it },
                )
                _statusText.value = if (nextStatus == DeliveryStatus.DELIVERY_FAILED) {
                    "Peer ACK failed after $MAX_PEER_RETRIES attempts for ${item.messageId.take(8)} (preserved in queue)"
                } else {
                    "ACK timeout for ${item.messageId.take(8)} — retry #$nextAttempt in ${(delayMs ?: 0L) / 1000}s"
                }
            }
            inFlightAckJobs[item.messageId] = ackWatchdog

            connectionsClient
                .sendPayload(endpointId, Payload.fromBytes(wireBytes))
                .addOnFailureListener { err ->
                    inFlightAckJobs.remove(item.messageId)?.cancel()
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
                _statusText.value = "Peer RELAY_ACK confirmed by $ackPeer for ${msgId.take(8)}"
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
                syncClient.postAlertReceipt(
                    alertId = alertId,
                    eventType = AlertDeliveryStatus.ALERT_ACK_RECEIVED,
                    viaPeerDeviceId = ackPeer,
                    detail = "Peer $ackPeer acknowledged receipt of offline alert.",
                )
                _statusText.value = "ALERT_ACK confirmed by $ackPeer for alert ${alertId.take(8)}"
            }
            return
        }

        if (frameType == "ALERT_ENVELOPE") {
            val incomingAlert = AegisAlertEnvelope.fromWireJson(raw) ?: return
            if (incomingAlert.isExpired()) return
            // Cryptographic asymmetric ECDSA P-256 verification using pinned backend public key
            val pubKey = AegisPreferences.getAlertPublicKeySpki(context)
            if (!incomingAlert.verifyCryptographicSignature(pubKey)) {
                _statusText.value = "Rejected unverified/tampered alert ${incomingAlert.alertId.take(8)} from peer"
                return
            }
            if (dao.hasAlert(incomingAlert.alertId)) {
                val ack = AegisAlertEnvelope.buildAlertAckJson(incomingAlert.alertId, localDeviceId)
                connectionsClient.sendPayload(endpointId, Payload.fromBytes(ack.toByteArray(StandardCharsets.UTF_8)))
                return
            }

            val relayedAlert = incomingAlert.withRelayHop(localDeviceId)
            val peerName = _peers.value[endpointId]?.peerName?.removePrefix("AEGIS:") ?: endpointId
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
            // Generate visible local Android system notification for newly received offline alert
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
            // Send genuine ALERT_ACK back to sending peer
            val ack = AegisAlertEnvelope.buildAlertAckJson(relayedAlert.alertId, localDeviceId)
            connectionsClient.sendPayload(endpointId, Payload.fromBytes(ack.toByteArray(StandardCharsets.UTF_8)))
            _statusText.value = "Offline alert '${relayedAlert.title}' received from $peerName (hop ${relayedAlert.hopCount}/${relayedAlert.ttlHops})"

            // Continue relaying to other connected unseen peers if TTL permits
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
                // Re-send ACK for idempotent duplicate suppression without duplicating local records
                val ack = AegisEnvelope.buildRelayAckJson(incoming.messageId, localDeviceId)
                connectionsClient.sendPayload(endpointId, Payload.fromBytes(ack.toByteArray(StandardCharsets.UTF_8)))
                return
            }

            // 1. Persist locally first as PEER_RECEIVED and emit genuine RELAY_ACK
            // Append signed relay hop metadata WITHOUT modifying the immutable original E2E envelope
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
            val ack = AegisEnvelope.buildRelayAckJson(relayed.messageId, localDeviceId)
            connectionsClient.sendPayload(endpointId, Payload.fromBytes(ack.toByteArray(StandardCharsets.UTF_8)))

            // 2. Dynamic Gateway Check FIRST: if internet is validated, attempt backend cloud sync
            var syncedToCloud = false
            if (syncClient.hasActiveInternet()) {
                dao.updateDeliveryStatus(relayed.messageId, DeliveryStatus.QUEUED_FOR_CLOUD)
                val outcome = syncClient.syncPendingBatch(manualTrigger = false)
                syncedToCloud =
                    outcome.backendReachable &&
                        dao.getDeliveryStatus(relayed.messageId) == DeliveryStatus.SYNCED_SERVER
            }

            if (syncedToCloud) {
                _statusText.value =
                    "Gateway synced ${relayed.messageId.take(8)} to backend (SYNCED_SERVER); halted peer forwarding"
                return
            }

            // 3. Offline OR backend unreachable -> enqueue WorkManager retry & attempt fallback peer relay
            SyncWorker.enqueueWhenOnline(context, replaceExisting = false)
            val otherPeers = _peers.value.values
                .filter { it.connected && it.endpointId != endpointId }
                .map { it.endpointId }

            if (otherPeers.isNotEmpty() && relayed.hopCount < relayed.ttlHops) {
                otherPeers.forEach { forwardPendingToPeer(it, forceNow = true) }
                _statusText.value =
                    "Backend unavailable — retained ${relayed.messageId.take(8)} & relaying to ${otherPeers.size} peer(s)"
            } else {
                _statusText.value = if (syncClient.hasActiveInternet()) {
                    "Backend unreachable — ${relayed.messageId.take(8)} retained as QUEUED_FOR_CLOUD"
                } else {
                    "Offline — ${relayed.messageId.take(8)} stored (hop ${relayed.hopCount}/${relayed.ttlHops}) awaiting gateway/peer"
                }
            }
        }
    }

    companion object {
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
