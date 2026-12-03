package com.aegis.emergency.ui

import android.Manifest
import android.annotation.SuppressLint
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import com.aegis.emergency.data.auth.AuthenticatedCitizen
import com.aegis.emergency.data.auth.SecureAuthStorage
import com.aegis.emergency.data.local.AegisDatabase
import com.aegis.emergency.data.local.AlertEntity
import com.aegis.emergency.data.local.CitizenReportEntity
import com.aegis.emergency.data.local.DeliveryStatus
import com.aegis.emergency.data.local.OutboxMessageEntity
import com.aegis.emergency.data.local.SeenMessageEntity
import com.aegis.emergency.data.sync.AegisPreferences
import com.aegis.emergency.data.sync.BackendReachability
import com.aegis.emergency.data.sync.BackendSyncClient
import com.aegis.emergency.data.sync.SyncWorker
import com.aegis.emergency.data.sync.toAlertEnvelope
import com.aegis.emergency.data.sync.toOutboxEntity
import java.security.MessageDigest
import com.aegis.emergency.p2p.AegisMeshForegroundService
import com.aegis.emergency.p2p.NearbyRelayManager
import com.aegis.emergency.protocol.AegisEnvelope
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import com.google.android.gms.tasks.CancellationTokenSource
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private val NavyBg = Color(0xFF060A13)
private val GlassSurface = Color(0xCC111827)
private val GlassBorder = Color(0x3394A3B8)
private val EmergencyRed = Color(0xFFDC2626)
private val AccentSky = Color(0xFF38BDF8)
private val AccentEmerald = Color(0xFF10B981)
private val AccentAmber = Color(0xFFFBBF24)
private val AccentMuted = Color(0xFF94A3B8)

private val EMERGENCY_CATEGORIES = listOf(
    "MEDICAL" to "Medical",
    "FIRE" to "Fire",
    "FLOOD" to "Flood",
    "EARTHQUAKE" to "Earthquake",
    "STRUCTURAL_COLLAPSE" to "Collapse",
    "LANDSLIDE" to "Landslide",
    "OTHER" to "Other / Rescue",
)

private fun formatEpochTime(epochMs: Long?): String {
    if (epochMs == null || epochMs <= 0L) return "Not attempted"
    val fmt = SimpleDateFormat("HH:mm:ss", Locale.US)
    return fmt.format(Date(epochMs))
}

private fun statusColor(status: String): Color = when (status) {
    DeliveryStatus.SYNCED_SERVER, "RESOLVED" -> AccentEmerald
    DeliveryStatus.ACK_RECEIVED, "VERIFIED", "IN_PROGRESS" -> AccentSky
    DeliveryStatus.PEER_RECEIVED, DeliveryStatus.QUEUED_FOR_CLOUD, "DISPATCH_PENDING" -> AccentAmber
    DeliveryStatus.RETRY_PENDING, DeliveryStatus.SEARCHING_FOR_PEERS -> Color(0xFFF97316)
    DeliveryStatus.DELIVERY_FAILED, DeliveryStatus.EXPIRED, "FALSE_ALARM" -> Color(0xFFF87171)
    else -> AccentMuted
}

private fun formatClassificationLabel(classification: String): String = when (classification) {
    "OFFICIAL_WARNING" -> "Verified Official Government Alert"
    "PREDICTED_RISK" -> "Forecast-Based Risk Notice"
    else -> "Internal AEGIS Operations Alert"
}

@SuppressLint("MissingPermission")
@Composable
fun AegisAppScreen(
    nearbyManager: NearbyRelayManager,
    openAlertsSignal: Int = 0,
    highlightedAlertId: String? = null,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val dao = remember { AegisDatabase.getInstance(context).aegisDao() }
    val syncClient = remember { BackendSyncClient(context) }
    val authStorage = remember { SecureAuthStorage(context) }
    val deviceId = remember { AegisPreferences.getOrCreateDeviceId(context) }

    var authChecked by remember { mutableStateOf(false) }
    var currentUser by remember { mutableStateOf<AuthenticatedCitizen?>(authStorage.getUser()) }

    LaunchedEffect(Unit) {
        val verified = syncClient.verifySessionIfOnline()
        currentUser = verified
        authChecked = true
        if (verified != null && syncClient.hasActiveInternet()) {
            syncClient.fetchAndStoreActiveAlerts()
            syncClient.fetchMySubmittedReports()
        }
    }

    if (!authChecked) {
        Box(
            modifier = Modifier.fillMaxSize().background(NavyBg),
            contentAlignment = Alignment.Center,
        ) {
            Text("Verifying AEGIS session...", color = AccentMuted, fontSize = 14.sp)
        }
        return
    }

    if (currentUser == null) {
        NativeAuthScreen(
            syncClient = syncClient,
            onAuthenticated = { user ->
                currentUser = user
                scope.launch {
                    if (syncClient.hasActiveInternet()) {
                        syncClient.fetchAndStoreActiveAlerts()
                        syncClient.fetchMySubmittedReports()
                        nearbyManager.forwardActiveAlertsToConnectedPeers()
                    }
                }
            },
        )
        return
    }

    val user = currentUser!!
    val outbox by dao.observeOutbox().collectAsState(initial = emptyList())
    val alerts by dao.observeAlerts().collectAsState(initial = emptyList())
    val myReports by dao.observeCitizenReports().collectAsState(initial = emptyList())
    val meshRunning by nearbyManager.isRunning.collectAsState()
    val fgServiceRunning by AegisMeshForegroundService.serviceRunning.collectAsState()
    val meshStatus by nearbyManager.statusText.collectAsState()
    val peers by nearbyManager.peers.collectAsState()
    val internetOnline by nearbyManager.internetOnline.collectAsState()
    val backendReachability by BackendSyncClient.reachability.collectAsState()

    var selectedTab by remember { mutableIntStateOf(if (openAlertsSignal > 0) 1 else 0) }
    LaunchedEffect(openAlertsSignal) {
        if (openAlertsSignal > 0) selectedTab = 1
    }

    var incidentType by remember { mutableStateOf("MEDICAL") }
    var description by remember { mutableStateOf("") }
    // Never invent fake GPS coordinates: start null until real GPS is captured or entered manually
    var latitude by remember { mutableStateOf<Double?>(null) }
    var longitude by remember { mutableStateOf<Double?>(null) }
    var accuracyMeters by remember { mutableStateOf<Float?>(null) }
    var gpsStatus by remember { mutableStateOf("Location not captured yet") }
    var manualLocationMode by remember { mutableStateOf(false) }
    var manualLatText by remember { mutableStateOf("") }
    var manualLonText by remember { mutableStateOf("") }
    var feedback by remember { mutableStateOf<String?>(null) }
    var reportsSubTab by remember { mutableIntStateOf(0) } // 0 = Server Reports, 1 = Local Queue
    var selectedAlertForDetails by remember { mutableStateOf<AlertEntity?>(null) }
    val pinnedPublicKeySpki = remember { AegisPreferences.getAlertPublicKeySpki(context) }

    fun captureLiveGps() {
        val hasFine = ContextCompat.checkSelfPermission(
            context, Manifest.permission.ACCESS_FINE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
        val hasCoarse = ContextCompat.checkSelfPermission(
            context, Manifest.permission.ACCESS_COARSE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasFine && !hasCoarse) {
            gpsStatus = "Location permission denied — use Manual Coordinates fallback below."
            manualLocationMode = true
            return
        }
        gpsStatus = "Acquiring GPS fix..."
        val fused = LocationServices.getFusedLocationProviderClient(context)
        val cts = CancellationTokenSource()
        fused.getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, cts.token)
            .addOnSuccessListener { loc ->
                if (loc != null) {
                    latitude = loc.latitude
                    longitude = loc.longitude
                    accuracyMeters = if (loc.hasAccuracy()) loc.accuracy else null
                    val accText = accuracyMeters?.let { " (±${it.toInt()}m)" } ?: ""
                    gpsStatus = "GPS locked: ${"%.5f".format(loc.latitude)}, ${"%.5f".format(loc.longitude)}$accText"
                } else {
                    fused.lastLocation.addOnSuccessListener { last ->
                        if (last != null) {
                            latitude = last.latitude
                            longitude = last.longitude
                            accuracyMeters = if (last.hasAccuracy()) last.accuracy else null
                            gpsStatus = "Last known GPS: ${"%.5f".format(last.latitude)}, ${"%.5f".format(last.longitude)}"
                        } else {
                            gpsStatus = "GPS unavailable indoors — enter Manual Coordinates below."
                            manualLocationMode = true
                        }
                    }
                }
            }
            .addOnFailureListener {
                gpsStatus = "GPS unavailable — enter Manual Coordinates below."
                manualLocationMode = true
            }
    }

    val requiredPermissions = remember {
        buildList {
            add(Manifest.permission.ACCESS_FINE_LOCATION)
            add(Manifest.permission.ACCESS_COARSE_LOCATION)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                add(Manifest.permission.BLUETOOTH_SCAN)
                add(Manifest.permission.BLUETOOTH_ADVERTISE)
                add(Manifest.permission.BLUETOOTH_CONNECT)
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                add(Manifest.permission.NEARBY_WIFI_DEVICES)
                add(Manifest.permission.POST_NOTIFICATIONS)
            }
        }.toTypedArray()
    }

    val permLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { grants ->
        val locGranted = grants[Manifest.permission.ACCESS_FINE_LOCATION] == true ||
            grants[Manifest.permission.ACCESS_COARSE_LOCATION] == true
        if (locGranted) {
            captureLiveGps()
        } else {
            gpsStatus = "Location permission denied — manual coordinates remain available."
            manualLocationMode = true
        }
        val nearbyReady = grants.entries
            .filter {
                it.key != Manifest.permission.POST_NOTIFICATIONS &&
                    it.key != Manifest.permission.ACCESS_FINE_LOCATION &&
                    it.key != Manifest.permission.ACCESS_COARSE_LOCATION
            }
            .all { it.value }
        if (nearbyReady) {
            AegisMeshForegroundService.start(context)
        }
    }

    fun submitEmergencyReport() {
        val resolvedLat = if (manualLocationMode) manualLatText.toDoubleOrNull() else latitude
        val resolvedLon = if (manualLocationMode) manualLonText.toDoubleOrNull() else longitude
        if (resolvedLat == null || resolvedLon == null || resolvedLat !in -90.0..90.0 || resolvedLon !in -180.0..180.0) {
            feedback = "Capture live GPS or enter valid manual coordinates before submitting."
            manualLocationMode = true
            return
        }
        val text = description.trim().ifBlank {
            "Emergency SOS requested by ${user.fullName} (${user.username})."
        }
        scope.launch {
            val env = AegisEnvelope.createNewSos(
                originDeviceId = "${user.fullName} (${user.username})|$deviceId",
                incidentType = incidentType,
                description = text,
                latitude = resolvedLat,
                longitude = resolvedLon,
                priority = "CRITICAL",
            )
            // 1. Always persist locally in Room before any transmission attempt
            dao.markSeen(SeenMessageEntity(messageId = env.messageId))
            dao.upsertOutbox(env.toOutboxEntity(DeliveryStatus.SAVED_LOCAL))
            description = ""

            if (syncClient.hasActiveInternet()) {
                dao.updateDeliveryStatus(env.messageId, DeliveryStatus.QUEUED_FOR_CLOUD)
                val outcome = syncClient.syncPendingBatch(manualTrigger = false)
                if (outcome.syncedCount > 0 && dao.getDeliveryStatus(env.messageId) == DeliveryStatus.SYNCED_SERVER) {
                    syncClient.fetchMySubmittedReports()
                    feedback = "Confirmed by AEGIS backend (SYNCED_SERVER)."
                } else {
                    SyncWorker.enqueueWhenOnline(context, replaceExisting = false)
                    nearbyManager.onNewSosQueued()
                    feedback = "Backend unreachable — saved as QUEUED_FOR_CLOUD & attempting Nearby peer relay."
                }
            } else {
                SyncWorker.enqueueWhenOnline(context, replaceExisting = false)
                if (meshRunning) {
                    if (peers.values.none { it.connected }) {
                        dao.updateDeliveryStatus(env.messageId, DeliveryStatus.SEARCHING_FOR_PEERS)
                    }
                    nearbyManager.onNewSosQueued()
                    feedback = if (peers.values.any { it.connected }) {
                        "Offline — saved locally and relaying to connected peer (awaiting RELAY_ACK)."
                    } else {
                        "Offline — saved locally; searching for nearby AEGIS peers."
                    }
                } else {
                    feedback = "Offline — SAVED_LOCAL. Start Offline Mesh to discover nearby AEGIS phones."
                }
            }
        }
    }

    Scaffold(
        containerColor = NavyBg,
        bottomBar = {
            NavigationBar(containerColor = Color(0xFF0B1120)) {
                NavigationBarItem(
                    selected = selectedTab == 0,
                    onClick = { selectedTab = 0 },
                    icon = { Text("SOS", fontWeight = FontWeight.Bold) },
                    label = { Text("Emergency") },
                )
                NavigationBarItem(
                    selected = selectedTab == 1,
                    onClick = { selectedTab = 1 },
                    icon = { Text("${alerts.size}", fontWeight = FontWeight.Bold) },
                    label = { Text("Alerts") },
                )
                NavigationBarItem(
                    selected = selectedTab == 2,
                    onClick = { selectedTab = 2 },
                    icon = { Text("${myReports.size + outbox.size}", fontWeight = FontWeight.Bold) },
                    label = { Text("My Reports") },
                )
                NavigationBarItem(
                    selected = selectedTab == 3,
                    onClick = { selectedTab = 3 },
                    icon = { Text("${peers.values.count { it.connected }}", fontWeight = FontWeight.Bold) },
                    label = { Text("Mesh") },
                )
            }
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            // Top Status Bar
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("AEGIS", color = Color.White, fontSize = 19.sp, fontWeight = FontWeight.ExtraBold)
                    Text("${user.fullName} (@${user.username})", color = AccentMuted, fontSize = 11.sp)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
                    StatusPill(
                        text = if (internetOnline) "NET: ON" else "NET: OFF",
                        color = if (internetOnline) AccentEmerald else AccentAmber,
                    )
                    val apiLabel = when (backendReachability) {
                        BackendReachability.REACHABLE -> "API: OK"
                        BackendReachability.UNREACHABLE -> "API: DOWN"
                        BackendReachability.UNKNOWN -> "API: ?"
                    }
                    val apiColor = when (backendReachability) {
                        BackendReachability.REACHABLE -> AccentEmerald
                        BackendReachability.UNREACHABLE -> Color(0xFFF87171)
                        BackendReachability.UNKNOWN -> AccentMuted
                    }
                    StatusPill(text = apiLabel, color = apiColor)
                }
            }

            when (selectedTab) {
                0 -> {
                    Column(
                        modifier = Modifier.verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        // SOS Action Card
                        Box(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(22.dp))
                                .background(GlassSurface)
                                .border(1.dp, GlassBorder, RoundedCornerShape(22.dp))
                                .padding(16.dp),
                            contentAlignment = Alignment.Center,
                        ) {
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Button(
                                    onClick = { submitEmergencyReport() },
                                    shape = CircleShape,
                                    colors = ButtonDefaults.buttonColors(containerColor = EmergencyRed),
                                    modifier = Modifier.size(124.dp),
                                ) {
                                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                        Text("SOS", fontSize = 26.sp, fontWeight = FontWeight.Black, color = Color.White)
                                        Text("SEND HELP", fontSize = 10.sp, color = Color(0xFFFECACA))
                                    }
                                }
                                Spacer(Modifier.height(8.dp))
                                Text(gpsStatus, color = AccentSky, fontSize = 11.sp)
                                Text(
                                    text = if (fgServiceRunning && meshRunning) {
                                        "Offline Mesh ACTIVE · ${peers.values.count { it.connected }} peer(s) connected"
                                    } else {
                                        "Offline Mesh IDLE — tap Grant Permissions to enable Nearby discovery"
                                    },
                                    color = if (meshRunning) AccentEmerald else AccentAmber,
                                    fontSize = 11.sp,
                                )
                                Spacer(Modifier.height(6.dp))
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedButton(onClick = { permLauncher.launch(requiredPermissions) }) {
                                        Text("Capture GPS & Start Mesh", color = Color.White, fontSize = 11.sp)
                                    }
                                    TextButton(onClick = { manualLocationMode = !manualLocationMode }) {
                                        Text(
                                            if (manualLocationMode) "Use GPS" else "Manual GPS",
                                            color = AccentSky,
                                            fontSize = 11.sp,
                                        )
                                    }
                                }
                            }
                        }

                        if (manualLocationMode) {
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                OutlinedTextField(
                                    value = manualLatText,
                                    onValueChange = { manualLatText = it },
                                    label = { Text("Latitude") },
                                    modifier = Modifier.weight(1f),
                                    singleLine = true,
                                )
                                OutlinedTextField(
                                    value = manualLonText,
                                    onValueChange = { manualLonText = it },
                                    label = { Text("Longitude") },
                                    modifier = Modifier.weight(1f),
                                    singleLine = true,
                                )
                            }
                        }

                        Text("Incident Category", color = AccentMuted, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                        Row(
                            modifier = Modifier.horizontalScroll(rememberScrollState()),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            EMERGENCY_CATEGORIES.forEach { (code, label) ->
                                val active = incidentType == code
                                OutlinedButton(
                                    onClick = { incidentType = code },
                                    colors = ButtonDefaults.outlinedButtonColors(
                                        containerColor = if (active) Color(0x3338BDF8) else Color.Transparent,
                                        contentColor = Color.White,
                                    ),
                                ) {
                                    Text(label, fontSize = 11.sp)
                                }
                            }
                        }

                        OutlinedTextField(
                            value = description,
                            onValueChange = { description = it },
                            label = { Text("Describe the emergency (linked to your account)") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = false,
                            maxLines = 3,
                        )

                        Button(
                            onClick = { submitEmergencyReport() },
                            colors = ButtonDefaults.buttonColors(containerColor = EmergencyRed),
                            modifier = Modifier.fillMaxWidth().height(48.dp),
                            shape = RoundedCornerShape(14.dp),
                        ) {
                            Text("Submit Emergency Report", fontWeight = FontWeight.Bold, color = Color.White)
                        }

                        Text(
                            "Privacy: Location is collected only when you grant permission or enter manual coordinates for an emergency report.",
                            color = AccentMuted,
                            fontSize = 10.sp,
                        )

                        feedback?.let { Text(it, color = AccentEmerald, fontSize = 12.sp) }
                    }
                }

                1 -> {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("Emergency Alerts (${alerts.size})", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 15.sp)
                        Button(onClick = {
                            scope.launch {
                                val count = syncClient.fetchAndStoreActiveAlerts()
                                nearbyManager.forwardActiveAlertsToConnectedPeers()
                                feedback = if (count > 0) "Synced $count active alert(s)." else "No new server alerts (or offline)."
                            }
                        }) {
                            Text("Refresh", fontSize = 11.sp)
                        }
                    }
                    feedback?.let { Text(it, color = AccentSky, fontSize = 11.sp) }

                    if (alerts.isEmpty()) {
                        Text(
                            "No active emergency alerts stored. Verified alerts published by Command Centre appear here both online and via Nearby peer relay when offline.",
                            color = AccentMuted,
                            fontSize = 12.sp,
                        )
                    } else {
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            items(alerts, key = { it.alertId }) { alert ->
                                val verifiedNow = remember(alert.alertId, alert.signatureEcdsa, pinnedPublicKeySpki) {
                                    alert.cryptographicallyVerified &&
                                        alert.toAlertEnvelope().verifyCryptographicSignature(pinnedPublicKeySpki)
                                }
                                AlertDiagnosticCard(
                                    alert = alert,
                                    verifiedNow = verifiedNow,
                                    highlighted = highlightedAlertId == alert.alertId,
                                    onClick = { selectedAlertForDetails = alert },
                                )
                            }
                        }
                    }

                    selectedAlertForDetails?.let { detailAlert ->
                        val detailVerified = remember(detailAlert.alertId, detailAlert.signatureEcdsa, pinnedPublicKeySpki) {
                            detailAlert.cryptographicallyVerified &&
                                detailAlert.toAlertEnvelope().verifyCryptographicSignature(pinnedPublicKeySpki)
                        }
                        AlertDetailDialog(
                            alert = detailAlert,
                            verifiedNow = detailVerified,
                            pinnedPublicKeySpki = pinnedPublicKeySpki,
                            onDismiss = { selectedAlertForDetails = null },
                        )
                    }
                }

                2 -> {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(
                            onClick = { reportsSubTab = 0 },
                            colors = ButtonDefaults.buttonColors(
                                containerColor = if (reportsSubTab == 0) AccentSky else GlassSurface,
                            ),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("My Reports (${myReports.size})", fontSize = 11.sp, color = Color.White)
                        }
                        Button(
                            onClick = { reportsSubTab = 1 },
                            colors = ButtonDefaults.buttonColors(
                                containerColor = if (reportsSubTab == 1) AccentSky else GlassSurface,
                            ),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("Sync Queue (${outbox.size})", fontSize = 11.sp, color = Color.White)
                        }
                    }

                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(
                            onClick = {
                                scope.launch {
                                    val outcome = syncClient.syncPendingBatch(manualTrigger = true)
                                    val fetched = syncClient.fetchMySubmittedReports()
                                    feedback = "${outcome.message} Loaded $fetched server report(s)."
                                }
                            },
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("Sync & Refresh", fontSize = 11.sp)
                        }
                        OutlinedButton(
                            onClick = { nearbyManager.triggerForwardToConnectedPeers() },
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("Relay Offline Queue", color = Color.White, fontSize = 11.sp)
                        }
                    }

                    if (!internetOnline) {
                        Text(
                            "Offline mode: displaying locally cached reports & pending outbox.",
                            color = AccentAmber,
                            fontSize = 11.sp,
                        )
                    }
                    feedback?.let { Text(it, color = AccentSky, fontSize = 11.sp) }

                    if (reportsSubTab == 0) {
                        if (myReports.isEmpty()) {
                            Text(
                                "No synced reports found for your account yet. Submitted reports appear here after server confirmation.",
                                color = AccentMuted,
                                fontSize = 12.sp,
                            )
                        } else {
                            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                items(myReports, key = { it.incidentId }) { rep ->
                                    CitizenReportCard(report = rep, isOffline = !internetOnline)
                                }
                            }
                        }
                    } else {
                        if (outbox.isEmpty()) {
                            Text("Local outbox is empty.", color = AccentMuted, fontSize = 12.sp)
                        } else {
                            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                items(outbox, key = { it.messageId }) { item ->
                                    DiagnosticMessageCard(item = item, currentDeviceId = deviceId)
                                }
                            }
                        }
                    }
                }

                else -> {
                    Column(
                        modifier = Modifier.verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Card(
                            colors = CardDefaults.cardColors(containerColor = GlassSurface),
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier.fillMaxWidth().border(1.dp, GlassBorder, RoundedCornerShape(14.dp)),
                        ) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text("Account Profile", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                                Text("Name: ${user.fullName}", color = Color(0xFFE2E8F0), fontSize = 12.sp)
                                Text("Username: @${user.username} · Role: ${user.role}", color = AccentMuted, fontSize = 11.sp)
                                Text("Device ID: $deviceId", color = AccentMuted, fontSize = 11.sp)
                                Spacer(Modifier.height(6.dp))
                                OutlinedButton(
                                    onClick = {
                                        scope.launch {
                                            syncClient.logout()
                                            currentUser = null
                                        }
                                    },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text("Sign Out", color = Color(0xFFF87171), fontWeight = FontWeight.Bold)
                                }
                            }
                        }

                        Text("Offline Peer-to-Peer Mesh (Nearby Connections)", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                        Text(meshStatus, color = AccentSky, fontSize = 12.sp)
                        Text(
                            "Foreground Service: ${if (fgServiceRunning) "RUNNING (survives minimize/lock)" else "STOPPED"}",
                            color = if (fgServiceRunning) AccentEmerald else AccentAmber,
                            fontSize = 11.sp,
                        )

                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(
                                onClick = {
                                    if (meshRunning || fgServiceRunning) {
                                        AegisMeshForegroundService.stop(context)
                                    } else {
                                        permLauncher.launch(requiredPermissions)
                                    }
                                },
                                modifier = Modifier.weight(1f),
                            ) {
                                Text(if (meshRunning || fgServiceRunning) "Stop P2P Radio" else "Start P2P Radio", fontSize = 12.sp)
                            }
                            OutlinedButton(
                                onClick = { nearbyManager.triggerForwardToConnectedPeers() },
                                modifier = Modifier.weight(1f),
                            ) {
                                Text("Relay Queue & Alerts", color = Color.White, fontSize = 12.sp)
                            }
                        }

                        Text("Connected / Discovered Peers (${peers.size})", color = AccentMuted, fontSize = 12.sp)
                        if (peers.isEmpty()) {
                            Text(
                                "No nearby AEGIS devices discovered yet. Discovery uses bounded backoff (20s -> 40s -> 60s -> 120s) to conserve battery while pending SOS exist.",
                                color = AccentMuted,
                                fontSize = 11.sp,
                            )
                        } else {
                            peers.values.forEach { p ->
                                Text(
                                    "• ${p.peerName} — ${if (p.connected) "CONNECTED" else "DISCOVERED"}",
                                    color = if (p.connected) AccentEmerald else AccentAmber,
                                    fontSize = 12.sp,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun NativeAuthScreen(
    syncClient: BackendSyncClient,
    onAuthenticated: (AuthenticatedCitizen) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var isRegister by remember { mutableStateOf(false) }
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var fullName by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(NavyBg)
            .padding(24.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Text("AEGIS", color = Color.White, fontSize = 28.sp, fontWeight = FontWeight.Black)
        Text(
            "When Networks Fail, We Don't.",
            color = EmergencyRed,
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(Modifier.height(20.dp))
        Text(
            if (isRegister) "Create Citizen Account" else "Citizen Sign In",
            color = Color.White,
            fontSize = 18.sp,
            fontWeight = FontWeight.Bold,
        )
        Spacer(Modifier.height(12.dp))

        if (isRegister) {
            OutlinedTextField(
                value = fullName,
                onValueChange = { fullName = it },
                label = { Text("Full Name") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = email,
                onValueChange = { email = it },
                label = { Text("Email (Optional)") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
            )
            Spacer(Modifier.height(8.dp))
        }

        OutlinedTextField(
            value = username,
            onValueChange = { username = it },
            label = { Text("Username") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
        )
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(
            value = password,
            onValueChange = { password = it },
            label = { Text("Password") },
            visualTransformation = PasswordVisualTransformation(),
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
        )

        error?.let {
            Spacer(Modifier.height(10.dp))
            Text(it, color = Color(0xFFF87171), fontSize = 12.sp)
        }

        Spacer(Modifier.height(16.dp))
        Button(
            onClick = {
                error = null
                loading = true
                scope.launch {
                    val res = if (isRegister) {
                        syncClient.registerCitizen(username, password, fullName, email)
                    } else {
                        syncClient.login(username, password)
                    }
                    loading = false
                    if (res.success && res.user != null) {
                        onAuthenticated(res.user)
                    } else {
                        error = res.error ?: "Authentication failed."
                    }
                }
            },
            enabled = !loading && username.isNotBlank() && password.isNotBlank(),
            colors = ButtonDefaults.buttonColors(containerColor = EmergencyRed),
            modifier = Modifier.fillMaxWidth().height(48.dp),
            shape = RoundedCornerShape(12.dp),
        ) {
            Text(
                if (loading) "Authenticating..." else if (isRegister) "Create Account" else "Sign In",
                fontWeight = FontWeight.Bold,
                color = Color.White,
            )
        }

        Spacer(Modifier.height(10.dp))
        TextButton(
            onClick = {
                error = null
                isRegister = !isRegister
            },
            modifier = Modifier.align(Alignment.CenterHorizontally),
        ) {
            Text(
                if (isRegister) "Already have an account? Sign In" else "New citizen? Create Account",
                color = AccentSky,
                fontSize = 12.sp,
            )
        }
    }
}

@Composable
private fun StatusPill(text: String, color: Color) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(50))
            .background(color.copy(alpha = 0.18f))
            .padding(horizontal = 9.dp, vertical = 4.dp)
    ) {
        Text(text = text, color = color, fontSize = 10.sp, fontWeight = FontWeight.Bold)
    }
}

@Composable
private fun CitizenReportCard(report: CitizenReportEntity, isOffline: Boolean) {
    Card(
        colors = CardDefaults.cardColors(containerColor = GlassSurface),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier.fillMaxWidth().border(1.dp, GlassBorder, RoundedCornerShape(14.dp)),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    "${report.incidentType.replace("_", " ")} · ${report.incidentId.take(8)}",
                    color = Color.White,
                    fontWeight = FontWeight.Bold,
                    fontSize = 12.sp,
                )
                StatusPill(text = report.serverStatus, color = statusColor(report.serverStatus))
            }
            Text(report.description, color = Color(0xFFE2E8F0), fontSize = 11.sp)
            Text(
                "GPS: ${"%.4f".format(report.latitude)}, ${"%.4f".format(report.longitude)} · Severity: ${report.severity}",
                color = AccentMuted,
                fontSize = 10.sp,
            )
            if (report.assignedTeamSummary.isNotBlank()) {
                Text(
                    "Assigned Unit: ${report.assignedTeamSummary}",
                    color = AccentSky,
                    fontSize = 10.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            Text(
                "Submitted: ${report.createdAtUtc}" + if (isOffline) " (Cached offline)" else "",
                color = AccentMuted,
                fontSize = 10.sp,
            )
        }
    }
}

@Composable
private fun AlertDiagnosticCard(
    alert: AlertEntity,
    verifiedNow: Boolean,
    highlighted: Boolean = false,
    onClick: () -> Unit = {},
) {
    val isPeer = alert.sourceChannel == "NEARBY_PEER"
    val sevColor = if (alert.severity == "EMERGENCY") Color(0xFFF87171) else AccentAmber
    Card(
        colors = CardDefaults.cardColors(containerColor = GlassSurface),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier
            .fillMaxWidth()
            .border(
                if (highlighted) 2.dp else 1.dp,
                if (highlighted) AccentSky else sevColor.copy(alpha = 0.45f),
                RoundedCornerShape(14.dp),
            )
            .clickable(onClick = onClick),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(alert.title, color = Color.White, fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.weight(1f))
                StatusPill(text = alert.severity, color = sevColor)
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (verifiedNow) {
                    StatusPill(text = "ECDSA P-256 VERIFIED", color = AccentEmerald)
                } else {
                    StatusPill(text = "UNVERIFIED", color = Color(0xFFF87171))
                }
                StatusPill(
                    text = if (isPeer) "OFFLINE PEER" else "DIRECT SERVER",
                    color = AccentSky,
                )
            }
            Text(alert.description, color = Color(0xFFE2E8F0), fontSize = 11.sp)
            Text(
                "${formatClassificationLabel(alert.recordClassification)} · Area: ${alert.affectedArea.ifBlank { alert.regionCode }}",
                color = AccentSky,
                fontSize = 10.sp,
            )
            Text(
                "Hops: ${alert.hopCount}/${alert.ttlHops} · Peer ACKs: ${alert.peerAckCount} · Source: ${alert.sourceName}",
                color = AccentMuted,
                fontSize = 10.sp,
            )
            Text("Expires: ${alert.effectiveUntilUtc} · Tap for verification details", color = AccentMuted, fontSize = 10.sp)
        }
    }
}

private fun spkiKeyFingerprintShort(spkiB64: String): String {
    if (spkiB64.isBlank()) return "NONE"
    return try {
        val digest = MessageDigest.getInstance("SHA-256").digest(spkiB64.toByteArray())
        digest.take(8).joinToString(":") { "%02X".format(it) }
    } catch (_: Exception) {
        spkiB64.take(16)
    }
}

@Composable
private fun AlertDetailDialog(
    alert: AlertEntity,
    verifiedNow: Boolean,
    pinnedPublicKeySpki: String,
    onDismiss: () -> Unit,
) {
    val isPeer = alert.sourceChannel == "NEARBY_PEER"
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Color(0xFF0F172A),
        title = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(alert.title, color = Color.White, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    StatusPill(
                        text = alert.severity,
                        color = if (alert.severity == "EMERGENCY") Color(0xFFF87171) else AccentAmber,
                    )
                    if (verifiedNow) {
                        StatusPill(text = "ECDSA P-256 VERIFIED", color = AccentEmerald)
                    } else {
                        StatusPill(text = "UNVERIFIED SIGNATURE", color = Color(0xFFF87171))
                    }
                }
            }
        },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(alert.description, color = Color(0xFFE2E8F0), fontSize = 12.sp)
                Text(
                    "Classification: ${formatClassificationLabel(alert.recordClassification)}",
                    color = AccentSky,
                    fontSize = 11.sp,
                )
                Text(
                    "Affected Area: ${alert.affectedArea.ifBlank { alert.regionCode }} (${alert.regionCode})",
                    color = Color(0xFFCBD5E1),
                    fontSize = 11.sp,
                )
                Text("Source: ${alert.sourceName}", color = Color(0xFFCBD5E1), fontSize = 11.sp)
                Text(
                    "Delivery Channel: ${if (isPeer) "Offline Nearby Connections Peer" else "Direct HTTPS Server"} · Hops: ${alert.hopCount}/${alert.ttlHops} · Peer ACKs: ${alert.peerAckCount}",
                    color = AccentMuted,
                    fontSize = 11.sp,
                )
                Text("Effective Until: ${alert.effectiveUntilUtc}", color = AccentMuted, fontSize = 11.sp)

                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(
                            if (verifiedNow) AccentEmerald.copy(alpha = 0.12f) else Color(0x22F87171)
                        )
                        .border(
                            1.dp,
                            if (verifiedNow) AccentEmerald.copy(alpha = 0.45f) else Color(0x66F87171),
                            RoundedCornerShape(10.dp),
                        )
                        .padding(10.dp),
                ) {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(
                            if (verifiedNow) "Cryptographic Authenticity: ECDSA P-256 VERIFIED" else "Cryptographic Authenticity: FAILED / UNVERIFIED",
                            color = if (verifiedNow) AccentEmerald else Color(0xFFF87171),
                            fontWeight = FontWeight.Bold,
                            fontSize = 11.sp,
                        )
                        Text(
                            "Algorithm: SHA256withECDSA (NIST P-256)",
                            color = Color(0xFFCBD5E1),
                            fontSize = 10.sp,
                        )
                        Text(
                            "Pinned Key SHA-256: ${spkiKeyFingerprintShort(pinnedPublicKeySpki)}",
                            color = Color(0xFFCBD5E1),
                            fontSize = 10.sp,
                        )
                        Text(
                            "Signature: ${if (alert.signatureEcdsa.isBlank()) "MISSING" else "${alert.signatureEcdsa.take(28)}..."}",
                            color = AccentMuted,
                            fontSize = 10.sp,
                        )
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) {
                Text("Close", color = AccentSky, fontWeight = FontWeight.Bold)
            }
        },
    )
}

@Composable
private fun DiagnosticMessageCard(item: OutboxMessageEntity, currentDeviceId: String) {
    val badgeColor = statusColor(item.deliveryStatus)
    Card(
        colors = CardDefaults.cardColors(containerColor = GlassSurface),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier
            .fillMaxWidth()
            .border(1.dp, GlassBorder, RoundedCornerShape(14.dp)),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    "${item.incidentType} · ${item.messageId.take(12)}",
                    color = Color.White,
                    fontWeight = FontWeight.Bold,
                    fontSize = 12.sp,
                )
                StatusPill(text = item.deliveryStatus, color = badgeColor)
            }
            Text(item.description, color = Color(0xFFCBD5E1), fontSize = 11.sp)
            Text("Origin: ${item.originDeviceId} · Current: $currentDeviceId", color = AccentMuted, fontSize = 10.sp)
            Text("Hops: ${item.hopCount}/${item.ttlHops} · Trace: ${item.hopTraceCsv}", color = AccentMuted, fontSize = 10.sp)
            Text(
                text = if (item.peerAckReceived) {
                    "Peer ACK: RECEIVED (from ${item.peerAckFromDeviceId ?: "peer"})"
                } else {
                    "Peer ACK: PENDING"
                },
                color = if (item.peerAckReceived) AccentSky else AccentAmber,
                fontSize = 10.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = if (item.deliveryStatus == DeliveryStatus.SYNCED_SERVER) {
                    "Server: ACCEPTED (incident ${item.linkedIncidentId?.take(8) ?: "confirmed"} @ ${item.serverAcceptedAtUtc ?: "confirmed"})"
                } else {
                    "Server: NOT ACCEPTED YET"
                },
                color = if (item.deliveryStatus == DeliveryStatus.SYNCED_SERVER) AccentEmerald else AccentMuted,
                fontSize = 10.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                "Retries: ${item.retryCount} · Last attempt: ${formatEpochTime(item.lastAttemptEpochMs)}" +
                    if (item.nextRetryEpochMs != null) " · Next: ${formatEpochTime(item.nextRetryEpochMs)}" else "",
                color = AccentMuted,
                fontSize = 10.sp,
            )
            if (!item.lastError.isNullOrBlank()) {
                Text("Note: ${item.lastError}", color = Color(0xFFFCA5A5), fontSize = 10.sp)
            }
        }
    }
}
