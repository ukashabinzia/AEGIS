package com.aegis.emergency.ui

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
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
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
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
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import com.aegis.emergency.R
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
import com.aegis.emergency.p2p.AegisMeshForegroundService
import com.aegis.emergency.p2p.NearbyPermissionHelper
import com.aegis.emergency.p2p.NearbyRelayManager
import com.aegis.emergency.p2p.PermissionActionResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import com.google.android.gms.tasks.CancellationTokenSource
import kotlinx.coroutines.launch
import java.security.MessageDigest

// AEGIS Minimalist Emergency Palette
private val EmergencyRed = Color(0xFFD92D3A)
private val LightBg = Color(0xFFF7F8FA)
private val CardSurface = Color(0xFFFFFFFF)
private val SubtleBorder = Color(0xFFE5E7EB)
private val MainText = Color(0xFF20242B)
private val SecondaryText = Color(0xFF737B87)
private val SuccessGreen = Color(0xFF23865B)
private val WarningAmber = Color(0xFFD97706)
private val InfoBlue = Color(0xFF2563EB)

private val EMERGENCY_CATEGORIES = listOf(
    "MEDICAL" to "Medical",
    "FIRE" to "Fire",
    "FLOOD" to "Flood",
    "EARTHQUAKE" to "Earthquake",
    "STRUCTURAL_COLLAPSE" to "Collapse",
    "LANDSLIDE" to "Landslide",
    "OTHER" to "Other",
)

private val REPORT_URGENCIES = listOf(
    "LOW" to "Low",
    "MEDIUM" to "Medium",
    "HIGH" to "High",
)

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

    var currentUser by remember { mutableStateOf(authStorage.getUser()) }
    var checkingSession by remember { mutableStateOf(currentUser != null) }

    LaunchedEffect(Unit) {
        if (currentUser != null) {
            currentUser = syncClient.verifySessionIfOnline()
        }
        checkingSession = false
        if (currentUser != null && syncClient.hasActiveInternet()) {
            syncClient.bootstrapDeviceCryptoIdentity()
            syncClient.fetchAndStoreActiveAlerts()
            syncClient.fetchMySubmittedReports()
        }
    }

    if (checkingSession) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(LightBg),
            contentAlignment = Alignment.Center,
        ) {
            Text("Verifying AEGIS session...", color = SecondaryText, fontSize = 14.sp)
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
                        syncClient.bootstrapDeviceCryptoIdentity()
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
    val serviceStartupRequested by AegisMeshForegroundService.serviceStartupRequested.collectAsState()
    val fgServiceRunning by AegisMeshForegroundService.serviceRunning.collectAsState()
    val advertisingActive by nearbyManager.advertisingActive.collectAsState()
    val advertisingFailureReason by nearbyManager.advertisingFailureReason.collectAsState()
    val discoveryActive by nearbyManager.discoveryActive.collectAsState()
    val discoveryFailureReason by nearbyManager.discoveryFailureReason.collectAsState()
    val peers by nearbyManager.peers.collectAsState()
    val internetOnline by nearbyManager.internetOnline.collectAsState()

    var selectedTab by remember { mutableIntStateOf(if (openAlertsSignal > 0) 1 else 0) }
    LaunchedEffect(openAlertsSignal) {
        if (openAlertsSignal > 0) selectedTab = 1
    }

    // Location state (never invented; null until real GPS or manual entry)
    var latitude by remember { mutableStateOf<Double?>(null) }
    var longitude by remember { mutableStateOf<Double?>(null) }
    var accuracyMeters by remember { mutableStateOf<Float?>(null) }
    var gpsStatus by remember { mutableStateOf("Locating GPS...") }

    // Separate SOS vs Ordinary Incident Report modals
    var showSosDialog by remember { mutableStateOf(false) }
    var showReportDialog by remember { mutableStateOf(false) }
    var selectedAlertForDetails by remember { mutableStateOf<AlertEntity?>(null) }
    var feedbackBanner by remember { mutableStateOf<Pair<Boolean, String>?>(null) }

    val lifecycleOwner = LocalLifecycleOwner.current
    val activity = remember(context) { context.findActivity() }
    val pinnedPublicKeySpki = remember { AegisPreferences.getAlertPublicKeySpki(context) }

    fun computeMissingRequiredPermissions(): List<String> {
        return NearbyPermissionHelper.missingRequiredNearbyPermissions(
            sdkInt = Build.VERSION.SDK_INT,
            isGranted = { perm ->
                ContextCompat.checkSelfPermission(context, perm) == PackageManager.PERMISSION_GRANTED
            },
        )
    }

    var missingRequiredPerms by remember { mutableStateOf(computeMissingRequiredPermissions()) }
    var hasRequestedPermissionsOnce by remember { mutableStateOf(false) }

    fun openAppSettings() {
        try {
            val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                data = Uri.fromParts("package", context.packageName, null)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
        } catch (_: Exception) {
            feedbackBanner = false to "Unable to open Android Settings automatically. Open Settings > Apps > AEGIS > Permissions."
        }
    }

    fun captureLiveGps() {
        val hasFine = ContextCompat.checkSelfPermission(
            context, Manifest.permission.ACCESS_FINE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
        val hasCoarse = ContextCompat.checkSelfPermission(
            context, Manifest.permission.ACCESS_COARSE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasFine && !hasCoarse) {
            gpsStatus = "Location permission needed"
            return
        }
        try {
            val fused = LocationServices.getFusedLocationProviderClient(context)
            val cts = CancellationTokenSource()
            @SuppressLint("MissingPermission")
            val task = fused.getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, cts.token)
            task.addOnSuccessListener { loc ->
                if (loc != null) {
                    latitude = loc.latitude
                    longitude = loc.longitude
                    accuracyMeters = loc.accuracy
                    gpsStatus = "GPS Ready (${"%.4f".format(loc.latitude)}, ${"%.4f".format(loc.longitude)} · ±${loc.accuracy.toInt()}m)"
                } else {
                    @SuppressLint("MissingPermission")
                    val lastTask = fused.lastLocation
                    lastTask.addOnSuccessListener { last ->
                        if (last != null) {
                            latitude = last.latitude
                            longitude = last.longitude
                            accuracyMeters = last.accuracy
                            gpsStatus = "GPS Ready (${"%.4f".format(last.latitude)}, ${"%.4f".format(last.longitude)})"
                        } else {
                            gpsStatus = "GPS signal unavailable — manual coordinates available"
                        }
                    }
                }
            }.addOnFailureListener {
                gpsStatus = "GPS unavailable — manual coordinates available"
            }
        } catch (_: Exception) {
            gpsStatus = "GPS unavailable"
        }
    }

    fun refreshPermissionStateAndAutoStart(showFeedbackIfStarted: Boolean = false) {
        val missing = computeMissingRequiredPermissions()
        missingRequiredPerms = missing
        captureLiveGps()
        if (missing.isEmpty() && AegisPreferences.isAutoMeshEnabled(context)) {
            AegisMeshForegroundService.start(context)
            if (showFeedbackIfStarted) {
                feedbackBanner = true to "Required permissions granted. Offline emergency relay started."
            }
        }
    }

    val permLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) {
        val missing = computeMissingRequiredPermissions()
        missingRequiredPerms = missing
        captureLiveGps()
        if (missing.isEmpty()) {
            AegisMeshForegroundService.start(context)
            feedbackBanner = true to "Nearby & Location permissions granted. Starting offline emergency relay..."
        } else {
            val names = missing.joinToString(", ") { NearbyPermissionHelper.friendlyPermissionName(it) }
            val anyPermanentlyDenied = activity != null && missing.any { perm ->
                !ActivityCompat.shouldShowRequestPermissionRationale(activity, perm)
            }
            feedbackBanner = false to if (anyPermanentlyDenied) {
                "Relay blocked: $names denied in Android. Tap Permissions again to open App Settings."
            } else {
                "Relay requires $names to discover nearby devices offline."
            }
        }
    }

    fun handlePermissionsAction(startRelayIfReady: Boolean) {
        val decision = NearbyPermissionHelper.evaluateAction(
            sdkInt = Build.VERSION.SDK_INT,
            hasRequestedBefore = hasRequestedPermissionsOnce,
            isGranted = { perm ->
                ContextCompat.checkSelfPermission(context, perm) == PackageManager.PERMISSION_GRANTED
            },
            shouldShowRationale = { perm ->
                activity?.let { ActivityCompat.shouldShowRequestPermissionRationale(it, perm) } ?: true
            },
        )
        missingRequiredPerms = decision.missingRequiredNearby
        when (decision.action) {
            PermissionActionResult.ALL_GRANTED -> {
                captureLiveGps()
                if (startRelayIfReady) {
                    AegisMeshForegroundService.start(context)
                    feedbackBanner = true to if (fgServiceRunning && advertisingActive && discoveryActive) {
                        "Offline emergency relay is active and scanning for nearby devices."
                    } else {
                        "All required permissions granted. Starting offline emergency relay..."
                    }
                } else {
                    if (decision.missingOptionalUx.isNotEmpty() && !hasRequestedPermissionsOnce) {
                        hasRequestedPermissionsOnce = true
                        permLauncher.launch(decision.missingOptionalUx.toTypedArray())
                    } else {
                        AegisMeshForegroundService.start(context)
                        feedbackBanner = true to "All required offline relay permissions are granted."
                    }
                }
            }
            PermissionActionResult.REQUEST_RUNTIME -> {
                hasRequestedPermissionsOnce = true
                permLauncher.launch(decision.allMissingToRequest.toTypedArray())
            }
            PermissionActionResult.OPEN_SETTINGS -> {
                val names = decision.missingRequiredNearby.joinToString(", ") { NearbyPermissionHelper.friendlyPermissionName(it) }
                feedbackBanner = false to "Opening Android Settings — please allow $names for offline relay."
                openAppSettings()
            }
        }
    }

    // Refresh permission state automatically when returning from Android Settings
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                refreshPermissionStateAndAutoStart(showFeedbackIfStarted = false)
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
        }
    }

    // Automatic P2P & GPS initialization on launch whenever Nearby radio permissions are granted
    LaunchedEffect(user.userId) {
        refreshPermissionStateAndAutoStart(showFeedbackIfStarted = false)
        if (syncClient.hasActiveInternet()) {
            syncClient.probeBackendHealth()
            syncClient.bootstrapDeviceCryptoIdentity()
            syncClient.syncPendingBatch(manualTrigger = false)
            syncClient.fetchAndStoreActiveAlerts()
            syncClient.fetchMySubmittedReports()
        }
    }

    fun submitProtectedMessage(
        isSos: Boolean,
        category: String,
        urgency: String,
        desc: String,
        lat: Double,
        lon: Double,
    ) {
        scope.launch {
            if (syncClient.hasActiveInternet() && AegisPreferences.getBackendRsaPublicKeySpki(context).isBlank()) {
                syncClient.bootstrapDeviceCryptoIdentity()
            }
            val env = syncClient.createProtectedCitizenEnvelope(
                user = user,
                incidentType = category,
                description = desc,
                latitude = lat,
                longitude = lon,
                isSos = isSos,
                reportedUrgency = if (isSos) "CRITICAL" else urgency,
            )
            dao.markSeen(SeenMessageEntity(messageId = env.messageId))
            dao.upsertOutbox(env.toOutboxEntity(DeliveryStatus.SAVED_LOCAL))

            val label = if (isSos) "Emergency SOS" else "Incident Report"
            if (syncClient.hasActiveInternet()) {
                dao.updateDeliveryStatus(env.messageId, DeliveryStatus.QUEUED_FOR_CLOUD)
                val outcome = syncClient.syncPendingBatch(manualTrigger = false)
                if (outcome.syncedCount > 0 && dao.getDeliveryStatus(env.messageId) == DeliveryStatus.SYNCED_SERVER) {
                    syncClient.fetchMySubmittedReports()
                    feedbackBanner = true to "$label accepted by AEGIS Command Centre (${if (env.isE2EEncrypted) "E2E Encrypted & Signed" else "Authenticated"})."
                } else {
                    SyncWorker.enqueueWhenOnline(context, replaceExisting = false)
                    nearbyManager.onNewSosQueued()
                    feedbackBanner = true to "$label saved locally and queued for automatic relay & cloud sync."
                }
            } else {
                SyncWorker.enqueueWhenOnline(context, replaceExisting = false)
                if (meshRunning) {
                    if (peers.values.none { it.connected }) {
                        dao.updateDeliveryStatus(env.messageId, DeliveryStatus.SEARCHING_FOR_PEERS)
                    }
                    nearbyManager.onNewSosQueued()
                    feedbackBanner = true to if (peers.values.any { it.connected }) {
                        "$label saved offline and encrypted for nearby relay (awaiting peer ACK)."
                    } else {
                        "$label saved offline. Automatic nearby relay is searching for AEGIS devices."
                    }
                } else {
                    feedbackBanner = true to "$label saved locally. Enable nearby permissions for automatic offline relay."
                }
            }
        }
    }

    Scaffold(
        containerColor = LightBg,
        bottomBar = {
            NavigationBar(
                containerColor = CardSurface,
                tonalElevation = 2.dp,
            ) {
                val navColors = NavigationBarItemDefaults.colors(
                    selectedIconColor = EmergencyRed,
                    selectedTextColor = EmergencyRed,
                    unselectedIconColor = SecondaryText,
                    unselectedTextColor = SecondaryText,
                    indicatorColor = EmergencyRed.copy(alpha = 0.10f),
                )
                NavigationBarItem(
                    selected = selectedTab == 0,
                    onClick = { selectedTab = 0 },
                    colors = navColors,
                    icon = { Text("SOS", fontWeight = FontWeight.ExtraBold, fontSize = 12.sp) },
                    label = { Text("Home", fontSize = 11.sp) },
                )
                NavigationBarItem(
                    selected = selectedTab == 1,
                    onClick = { selectedTab = 1 },
                    colors = navColors,
                    icon = { Text("${alerts.size}", fontWeight = FontWeight.Bold, fontSize = 13.sp) },
                    label = { Text("Alerts", fontSize = 11.sp) },
                )
                NavigationBarItem(
                    selected = selectedTab == 2,
                    onClick = { selectedTab = 2 },
                    colors = navColors,
                    icon = { Text("${myReports.size + outbox.count { it.deliveryStatus != DeliveryStatus.SYNCED_SERVER }}", fontWeight = FontWeight.Bold, fontSize = 13.sp) },
                    label = { Text("My Reports", fontSize = 11.sp) },
                )
                NavigationBarItem(
                    selected = selectedTab == 3,
                    onClick = { selectedTab = 3 },
                    colors = navColors,
                    icon = { Text("ID", fontWeight = FontWeight.Bold, fontSize = 12.sp) },
                    label = { Text("Profile", fontSize = 11.sp) },
                )
            }
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            // Minimal Top Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Image(
                        painter = painterResource(id = R.drawable.ic_aegis_logo),
                        contentDescription = "AEGIS Logo",
                        modifier = Modifier.size(34.dp),
                    )
                    Column {
                        Text("AEGIS", color = MainText, fontSize = 20.sp, fontWeight = FontWeight.Black, letterSpacing = 0.5.sp)
                        Text(user.fullName, color = SecondaryText, fontSize = 12.sp)
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                    StatusPill(
                        text = if (internetOnline) "Online" else "Offline",
                        color = if (internetOnline) SuccessGreen else WarningAmber,
                    )
                    val relayFullyActive = fgServiceRunning && advertisingActive && discoveryActive
                    val relayBlocked = missingRequiredPerms.isNotEmpty() || !discoveryFailureReason.isNullOrBlank() || !advertisingFailureReason.isNullOrBlank()
                    val relayPillText = when {
                        relayFullyActive -> "Relay Active"
                        relayBlocked -> "Relay Blocked"
                        fgServiceRunning || serviceStartupRequested || meshRunning -> "Relay Starting"
                        else -> "Relay Setup"
                    }
                    val relayPillColor = when {
                        relayFullyActive -> InfoBlue
                        relayBlocked -> EmergencyRed
                        fgServiceRunning || serviceStartupRequested || meshRunning -> WarningAmber
                        else -> SecondaryText
                    }
                    StatusPill(
                        text = relayPillText,
                        color = relayPillColor,
                        onClick = { handlePermissionsAction(startRelayIfReady = true) },
                    )
                }
            }

            // Actionable setup banner when required permissions are missing or discovery is blocked
            if (missingRequiredPerms.isNotEmpty() || !discoveryFailureReason.isNullOrBlank()) {
                val bannerTitle = if (missingRequiredPerms.isNotEmpty()) {
                    "Enable Automatic Emergency Relay"
                } else {
                    "Offline Relay Needs Attention"
                }
                val bannerSubtitle = when {
                    !discoveryFailureReason.isNullOrBlank() -> discoveryFailureReason!!
                    else -> {
                        val missingNames = missingRequiredPerms.joinToString(", ") {
                            NearbyPermissionHelper.friendlyPermissionName(it)
                        }
                        "Required for offline peer discovery: $missingNames."
                    }
                }
                Card(
                    colors = CardDefaults.cardColors(containerColor = CardSurface),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .border(1.dp, WarningAmber.copy(alpha = 0.45f), RoundedCornerShape(14.dp)),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(12.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(bannerTitle, color = MainText, fontWeight = FontWeight.Bold, fontSize = 12.sp)
                            Text(
                                bannerSubtitle,
                                color = SecondaryText,
                                fontSize = 11.sp,
                            )
                        }
                        Spacer(Modifier.size(8.dp))
                        Button(
                            onClick = { handlePermissionsAction(startRelayIfReady = true) },
                            colors = ButtonDefaults.buttonColors(containerColor = EmergencyRed),
                            shape = RoundedCornerShape(10.dp),
                        ) {
                            Text(
                                if (missingRequiredPerms.isNotEmpty()) "Allow" else "Retry",
                                fontSize = 11.sp,
                                color = Color.White,
                            )
                        }
                    }
                }
            }

            // Transient honest delivery banner
            feedbackBanner?.let { (ok, msg) ->
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = if (ok) SuccessGreen.copy(alpha = 0.08f) else EmergencyRed.copy(alpha = 0.08f)
                    ),
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .border(
                            1.dp,
                            if (ok) SuccessGreen.copy(alpha = 0.35f) else EmergencyRed.copy(alpha = 0.35f),
                            RoundedCornerShape(12.dp),
                        ),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            msg,
                            color = if (ok) SuccessGreen else EmergencyRed,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(onClick = { feedbackBanner = null }) {
                            Text("Dismiss", color = SecondaryText, fontSize = 11.sp)
                        }
                    }
                }
            }

            when (selectedTab) {
                // 1. HOME SCREEN
                0 -> {
                    Column(
                        modifier = Modifier
                            .fillMaxSize()
                            .verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(14.dp),
                    ) {
                        // Primary Emergency SOS Card
                        Card(
                            colors = CardDefaults.cardColors(containerColor = CardSurface),
                            shape = RoundedCornerShape(20.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .border(1.dp, SubtleBorder, RoundedCornerShape(20.dp)),
                        ) {
                            Column(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 24.dp, horizontal = 16.dp),
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                Text(
                                    "IMMEDIATE LIFE-SAFETY EMERGENCY",
                                    color = EmergencyRed,
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.Bold,
                                    letterSpacing = 0.8.sp,
                                )
                                Button(
                                    onClick = {
                                        captureLiveGps()
                                        showSosDialog = true
                                    },
                                    shape = CircleShape,
                                    colors = ButtonDefaults.buttonColors(containerColor = EmergencyRed),
                                    modifier = Modifier.size(144.dp),
                                    elevation = ButtonDefaults.buttonElevation(defaultElevation = 4.dp),
                                ) {
                                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                        Text("SOS", fontSize = 32.sp, fontWeight = FontWeight.Black, color = Color.White)
                                        Text("CRITICAL HELP", fontSize = 10.sp, fontWeight = FontWeight.SemiBold, color = Color(0xFFFEE2E2))
                                    }
                                }
                                Text(
                                    "Always routed as CRITICAL priority · End-to-End Encrypted",
                                    color = SecondaryText,
                                    fontSize = 11.sp,
                                )
                            }
                        }

                        // Separate Ordinary Incident Reporting Action (visually distinct from SOS)
                        Card(
                            colors = CardDefaults.cardColors(containerColor = CardSurface),
                            shape = RoundedCornerShape(16.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .border(1.dp, SubtleBorder, RoundedCornerShape(16.dp))
                                .clickable {
                                    captureLiveGps()
                                    showReportDialog = true
                                },
                        ) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(16.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                    Text("Report an Incident", color = MainText, fontWeight = FontWeight.Bold, fontSize = 15.sp)
                                    Text(
                                        "Non-life-threatening hazard, damage, or safety issue for triage review.",
                                        color = SecondaryText,
                                        fontSize = 12.sp,
                                    )
                                }
                                OutlinedButton(
                                    onClick = {
                                        captureLiveGps()
                                        showReportDialog = true
                                    },
                                    shape = RoundedCornerShape(10.dp),
                                ) {
                                    Text("Report", color = MainText, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                                }
                            }
                        }

                        // Location & Delivery Status Strip
                        Card(
                            colors = CardDefaults.cardColors(containerColor = CardSurface),
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp)),
                        ) {
                            Column(
                                modifier = Modifier.padding(14.dp),
                                verticalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text("Location Status", color = MainText, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                                    TextButton(onClick = { captureLiveGps() }) {
                                        Text("Refresh GPS", color = InfoBlue, fontSize = 11.sp)
                                    }
                                }
                                Text(gpsStatus, color = SecondaryText, fontSize = 12.sp)
                                Text(
                                    if (internetOnline) {
                                        "Internet connected · Also serving as an automatic relay gateway."
                                    } else {
                                        "Offline mode · Messages encrypt locally and relay automatically via nearby AEGIS phones."
                                    },
                                    color = if (internetOnline) SuccessGreen else WarningAmber,
                                    fontSize = 11.sp,
                                )
                            }
                        }

                        // Quick Navigation Summary Row
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            Card(
                                colors = CardDefaults.cardColors(containerColor = CardSurface),
                                shape = RoundedCornerShape(14.dp),
                                modifier = Modifier
                                    .weight(1f)
                                    .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp))
                                    .clickable { selectedTab = 1 },
                            ) {
                                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Text("Active Alerts", color = SecondaryText, fontSize = 11.sp)
                                    Text("${alerts.size}", color = MainText, fontSize = 22.sp, fontWeight = FontWeight.Bold)
                                    Text("Verified warnings", color = SuccessGreen, fontSize = 11.sp)
                                }
                            }
                            Card(
                                colors = CardDefaults.cardColors(containerColor = CardSurface),
                                shape = RoundedCornerShape(14.dp),
                                modifier = Modifier
                                    .weight(1f)
                                    .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp))
                                    .clickable { selectedTab = 2 },
                            ) {
                                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Text("My Reports", color = SecondaryText, fontSize = 11.sp)
                                    Text("${myReports.size}", color = MainText, fontSize = 22.sp, fontWeight = FontWeight.Bold)
                                    val queued = outbox.count { it.deliveryStatus != DeliveryStatus.SYNCED_SERVER }
                                    Text(
                                        if (queued > 0) "$queued pending sync" else "All synced",
                                        color = if (queued > 0) WarningAmber else SuccessGreen,
                                        fontSize = 11.sp,
                                    )
                                }
                            }
                        }
                    }
                }

                // 2. ALERTS SCREEN
                1 -> {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("Emergency Alerts (${alerts.size})", color = MainText, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                        OutlinedButton(
                            onClick = {
                                scope.launch {
                                    val count = syncClient.fetchAndStoreActiveAlerts()
                                    nearbyManager.forwardActiveAlertsToConnectedPeers()
                                    feedbackBanner = true to if (count > 0) "Synced $count verified alert(s)." else "Alert list is up to date."
                                }
                            },
                            shape = RoundedCornerShape(10.dp),
                        ) {
                            Text("Refresh", color = MainText, fontSize = 12.sp)
                        }
                    }

                    if (alerts.isEmpty()) {
                        Card(
                            colors = CardDefaults.cardColors(containerColor = CardSurface),
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp)),
                        ) {
                            Text(
                                "No active emergency alerts. Verified warnings issued by AEGIS Command Centre appear here online and via automatic offline relay.",
                                color = SecondaryText,
                                fontSize = 13.sp,
                                modifier = Modifier.padding(16.dp),
                            )
                        }
                    } else {
                        LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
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
                }

                // 3. MY REPORTS SCREEN (Automatic Sync — no manual Sync button needed)
                2 -> {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("My Reports", color = MainText, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                        StatusPill(
                            text = if (internetOnline) "Auto-Sync On" else "Waiting for connection",
                            color = if (internetOnline) SuccessGreen else WarningAmber,
                        )
                    }

                    val pendingLocal = outbox.filter {
                        it.originDeviceId == deviceId && it.deliveryStatus != DeliveryStatus.SYNCED_SERVER
                    }

                    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        if (pendingLocal.isNotEmpty()) {
                            item {
                                Text(
                                    "Pending Delivery (${pendingLocal.size})",
                                    color = WarningAmber,
                                    fontWeight = FontWeight.Bold,
                                    fontSize = 12.sp,
                                )
                            }
                            items(pendingLocal, key = { it.messageId }) { item ->
                                PendingSubmissionCard(item = item)
                            }
                        }

                        item {
                            Text(
                                "Submitted Reports (${myReports.size})",
                                color = SecondaryText,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 12.sp,
                            )
                        }

                        if (myReports.isEmpty()) {
                            item {
                                Card(
                                    colors = CardDefaults.cardColors(containerColor = CardSurface),
                                    shape = RoundedCornerShape(14.dp),
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp)),
                                ) {
                                    Text(
                                        if (internetOnline) {
                                            "You have not submitted any reports yet."
                                        } else {
                                            "Offline — previously synced reports will appear here when cached."
                                        },
                                        color = SecondaryText,
                                        fontSize = 13.sp,
                                        modifier = Modifier.padding(16.dp),
                                    )
                                }
                            }
                        } else {
                            items(myReports, key = { it.incidentId }) { report ->
                                CitizenReportCard(report = report, isOffline = !internetOnline)
                            }
                        }
                    }
                }

                // 4. PROFILE & SETTINGS SCREEN (Clean Citizen UI — no raw keys or Refresh Keys button)
                3 -> {
                    val e2eReady = remember(internetOnline) {
                        AegisPreferences.getBackendRsaPublicKeySpki(context).isNotBlank()
                    }
                    val pm = context.getSystemService(android.content.Context.POWER_SERVICE) as PowerManager
                    val ignoringBatteryOpt = pm.isIgnoringBatteryOptimizations(context.packageName)

                    Column(
                        modifier = Modifier
                            .fillMaxSize()
                            .verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        // Account Card
                        Card(
                            colors = CardDefaults.cardColors(containerColor = CardSurface),
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp)),
                        ) {
                            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text("Citizen Account", color = SecondaryText, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                                Text(user.fullName, color = MainText, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                                Text("@${user.username}", color = SecondaryText, fontSize = 12.sp)
                                Spacer(Modifier.height(6.dp))
                                OutlinedButton(
                                    onClick = {
                                        scope.launch {
                                            syncClient.logout()
                                            currentUser = null
                                        }
                                    },
                                    shape = RoundedCornerShape(10.dp),
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text("Sign Out", color = EmergencyRed, fontWeight = FontWeight.SemiBold)
                                }
                            }
                        }

                        // Simple Citizen-Friendly Protection Status (no raw keys/fingerprints)
                        Card(
                            colors = CardDefaults.cardColors(containerColor = CardSurface),
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp)),
                        ) {
                            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text("Message Protection", color = MainText, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                                    StatusPill(
                                        text = if (e2eReady) "Secure · Verified" else "Waiting for connection",
                                        color = if (e2eReady) SuccessGreen else WarningAmber,
                                    )
                                }
                                Text(
                                    "Your emergency messages are protected end-to-end automatically. Nearby relay devices cannot read your message or alter your identity.",
                                    color = SecondaryText,
                                    fontSize = 12.sp,
                                )
                            }
                        }

                        // Background Reliability & Permissions Guidance
                        Card(
                            colors = CardDefaults.cardColors(containerColor = CardSurface),
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .fillMaxWidth()
                                .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp)),
                        ) {
                            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("Offline Relay Setup", color = MainText, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                                Text(
                                    "Keep Bluetooth, Location, and Wi-Fi enabled and allow unrestricted battery usage so AEGIS can relay messages automatically when networks fail.",
                                    color = SecondaryText,
                                    fontSize = 11.sp,
                                )
                                if (missingRequiredPerms.isNotEmpty()) {
                                    Text(
                                        "Missing required: ${missingRequiredPerms.joinToString(", ") { NearbyPermissionHelper.friendlyPermissionName(it) }}",
                                        color = EmergencyRed,
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.Medium,
                                    )
                                } else if (!discoveryFailureReason.isNullOrBlank()) {
                                    Text(
                                        discoveryFailureReason!!,
                                        color = EmergencyRed,
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.Medium,
                                    )
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedButton(
                                        onClick = { handlePermissionsAction(startRelayIfReady = true) },
                                        modifier = Modifier.weight(1f),
                                        shape = RoundedCornerShape(10.dp),
                                    ) {
                                        Text(
                                            if (missingRequiredPerms.isNotEmpty()) "Permissions" else "Relay Ready",
                                            color = if (missingRequiredPerms.isNotEmpty()) EmergencyRed else SuccessGreen,
                                            fontSize = 12.sp,
                                            fontWeight = FontWeight.SemiBold,
                                        )
                                    }
                                    OutlinedButton(
                                        onClick = {
                                            try {
                                                val intent = Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                                                context.startActivity(intent)
                                            } catch (_: Exception) {
                                                try {
                                                    val fallback = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                                                        data = Uri.fromParts("package", context.packageName, null)
                                                    }
                                                    context.startActivity(fallback)
                                                } catch (_: Exception) {
                                                }
                                            }
                                        },
                                        modifier = Modifier.weight(1f),
                                        shape = RoundedCornerShape(10.dp),
                                    ) {
                                        Text(
                                            if (ignoringBatteryOpt) "Battery: Unrestricted" else "Battery Settings",
                                            color = if (ignoringBatteryOpt) SuccessGreen else MainText,
                                            fontSize = 11.sp,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // SOS Critical Emergency Confirmation Modal
    if (showSosDialog) {
        EmergencySubmissionDialog(
            isSos = true,
            initialLat = latitude,
            initialLon = longitude,
            gpsStatus = gpsStatus,
            onDismiss = { showSosDialog = false },
            onSubmit = { category, urgency, desc, lat, lon ->
                showSosDialog = false
                submitProtectedMessage(
                    isSos = true,
                    category = category,
                    urgency = urgency,
                    desc = desc,
                    lat = lat,
                    lon = lon,
                )
            },
        )
    }

    // Ordinary Incident Report Modal
    if (showReportDialog) {
        EmergencySubmissionDialog(
            isSos = false,
            initialLat = latitude,
            initialLon = longitude,
            gpsStatus = gpsStatus,
            onDismiss = { showReportDialog = false },
            onSubmit = { category, urgency, desc, lat, lon ->
                showReportDialog = false
                submitProtectedMessage(
                    isSos = false,
                    category = category,
                    urgency = urgency,
                    desc = desc,
                    lat = lat,
                    lon = lon,
                )
            },
        )
    }

    // Alert Cryptographic Verification Detail Dialog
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

@Composable
private fun EmergencySubmissionDialog(
    isSos: Boolean,
    initialLat: Double?,
    initialLon: Double?,
    gpsStatus: String,
    onDismiss: () -> Unit,
    onSubmit: (category: String, urgency: String, description: String, lat: Double, lon: Double) -> Unit,
) {
    var category by remember { mutableStateOf(if (isSos) "MEDICAL" else "OTHER") }
    var urgency by remember { mutableStateOf(if (isSos) "CRITICAL" else "MEDIUM") }
    var description by remember { mutableStateOf("") }
    var manualMode by remember { mutableStateOf(initialLat == null || initialLon == null) }
    var latText by remember { mutableStateOf(initialLat?.toString() ?: "") }
    var lonText by remember { mutableStateOf(initialLon?.toString() ?: "") }
    var validationError by remember { mutableStateOf<String?>(null) }

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = CardSurface,
        title = {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    if (isSos) "Confirm Critical SOS" else "Report an Incident",
                    color = if (isSos) EmergencyRed else MainText,
                    fontWeight = FontWeight.Bold,
                    fontSize = 17.sp,
                )
                Text(
                    if (isSos) {
                        "Submitted at CRITICAL emergency priority with end-to-end encryption."
                    } else {
                        "Submitted for standard triage assessment (not a critical SOS)."
                    },
                    color = SecondaryText,
                    fontSize = 11.sp,
                )
            }
        },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text("Category", color = MainText, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    EMERGENCY_CATEGORIES.forEach { (code, label) ->
                        val active = category == code
                        OutlinedButton(
                            onClick = { category = code },
                            colors = ButtonDefaults.outlinedButtonColors(
                                containerColor = if (active) {
                                    (if (isSos) EmergencyRed else InfoBlue).copy(alpha = 0.12f)
                                } else {
                                    Color.Transparent
                                },
                                contentColor = if (active) (if (isSos) EmergencyRed else InfoBlue) else MainText,
                            ),
                            shape = RoundedCornerShape(8.dp),
                        ) {
                            Text(label, fontSize = 11.sp, fontWeight = if (active) FontWeight.Bold else FontWeight.Normal)
                        }
                    }
                }

                if (!isSos) {
                    Text("Estimated Urgency", color = MainText, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        REPORT_URGENCIES.forEach { (code, label) ->
                            val active = urgency == code
                            OutlinedButton(
                                onClick = { urgency = code },
                                colors = ButtonDefaults.outlinedButtonColors(
                                    containerColor = if (active) InfoBlue.copy(alpha = 0.12f) else Color.Transparent,
                                    contentColor = if (active) InfoBlue else MainText,
                                ),
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(8.dp),
                            ) {
                                Text(label, fontSize = 11.sp)
                            }
                        }
                    }
                }

                OutlinedTextField(
                    value = description,
                    onValueChange = { description = it },
                    label = { Text(if (isSos) "Brief emergency details (optional)" else "Describe the incident") },
                    modifier = Modifier.fillMaxWidth(),
                    maxLines = 3,
                )

                Text(gpsStatus, color = SecondaryText, fontSize = 11.sp)
                if (manualMode) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(
                            value = latText,
                            onValueChange = { latText = it },
                            label = { Text("Lat") },
                            modifier = Modifier.weight(1f),
                            singleLine = true,
                        )
                        OutlinedTextField(
                            value = lonText,
                            onValueChange = { lonText = it },
                            label = { Text("Lon") },
                            modifier = Modifier.weight(1f),
                            singleLine = true,
                        )
                    }
                } else {
                    TextButton(onClick = { manualMode = true }) {
                        Text("Enter coordinates manually", color = InfoBlue, fontSize = 11.sp)
                    }
                }

                validationError?.let {
                    Text(it, color = EmergencyRed, fontSize = 11.sp, fontWeight = FontWeight.Medium)
                }
            }
        },
        confirmButton = {
            Button(
                onClick = {
                    val lat = if (manualMode) latText.trim().toDoubleOrNull() else initialLat
                    val lon = if (manualMode) lonText.trim().toDoubleOrNull() else initialLon
                    if (lat == null || lon == null || lat !in -90.0..90.0 || lon !in -180.0..180.0) {
                        validationError = "Valid GPS or manual coordinates are required."
                        manualMode = true
                        return@Button
                    }
                    val finalDesc = description.trim().ifBlank {
                        if (isSos) "Critical Emergency SOS ($category) requested." else ""
                    }
                    if (!isSos && finalDesc.length < 3) {
                        validationError = "Please enter a brief description of the incident."
                        return@Button
                    }
                    onSubmit(category, urgency, finalDesc, lat, lon)
                },
                colors = ButtonDefaults.buttonColors(
                    containerColor = if (isSos) EmergencyRed else MainText,
                ),
                shape = RoundedCornerShape(10.dp),
            ) {
                Text(if (isSos) "Send Critical SOS" else "Submit Report", color = Color.White, fontWeight = FontWeight.Bold)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Cancel", color = SecondaryText)
            }
        },
    )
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
            .background(LightBg)
            .padding(24.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Image(
                painter = painterResource(id = R.drawable.ic_aegis_logo),
                contentDescription = "AEGIS Logo",
                modifier = Modifier.size(48.dp),
            )
            Column {
                Text("AEGIS", color = MainText, fontSize = 30.sp, fontWeight = FontWeight.Black)
                Text(
                    "When Networks Fail, We Don't.",
                    color = EmergencyRed,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
        Spacer(Modifier.height(24.dp))
        Card(
            colors = CardDefaults.cardColors(containerColor = CardSurface),
            shape = RoundedCornerShape(18.dp),
            modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, SubtleBorder, RoundedCornerShape(18.dp)),
        ) {
            Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    if (isRegister) "Create Citizen Account" else "Citizen Sign In",
                    color = MainText,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
                if (isRegister) {
                    OutlinedTextField(
                        value = fullName,
                        onValueChange = { fullName = it },
                        label = { Text("Full Name") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = email,
                        onValueChange = { email = it },
                        label = { Text("Email (Optional)") },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                    )
                }
                OutlinedTextField(
                    value = username,
                    onValueChange = { username = it },
                    label = { Text("Username") },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                )
                OutlinedTextField(
                    value = password,
                    onValueChange = { password = it },
                    label = { Text("Password") },
                    visualTransformation = PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                )
                error?.let {
                    Text(it, color = EmergencyRed, fontSize = 12.sp)
                }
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
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(48.dp),
                    shape = RoundedCornerShape(12.dp),
                ) {
                    Text(
                        if (loading) "Authenticating..." else if (isRegister) "Create Account" else "Sign In",
                        fontWeight = FontWeight.Bold,
                        color = Color.White,
                    )
                }
                TextButton(
                    onClick = {
                        error = null
                        isRegister = !isRegister
                    },
                    modifier = Modifier.align(Alignment.CenterHorizontally),
                ) {
                    Text(
                        if (isRegister) "Already have an account? Sign In" else "New citizen? Create Account",
                        color = InfoBlue,
                        fontSize = 12.sp,
                    )
                }
            }
        }
    }
}

@Composable
private fun StatusPill(text: String, color: Color, onClick: (() -> Unit)? = null) {
    val baseModifier = Modifier
        .clip(RoundedCornerShape(50))
        .background(color.copy(alpha = 0.12f))
    val clickableModifier = if (onClick != null) baseModifier.clickable(onClick = onClick) else baseModifier
    Box(
        modifier = clickableModifier.padding(horizontal = 9.dp, vertical = 4.dp),
    ) {
        Text(text = text, color = color, fontSize = 10.sp, fontWeight = FontWeight.Bold)
    }
}

@Composable
private fun PendingSubmissionCard(item: OutboxMessageEntity) {
    val label = when (item.deliveryStatus) {
        DeliveryStatus.SAVED_LOCAL -> "Saved Locally"
        DeliveryStatus.SEARCHING_FOR_PEERS -> "Searching Relay"
        DeliveryStatus.PEER_RECEIVED, DeliveryStatus.ACK_RECEIVED -> "Peer Received"
        DeliveryStatus.QUEUED_FOR_CLOUD, DeliveryStatus.RETRY_PENDING -> "Waiting for connection"
        DeliveryStatus.SYNCING_SERVER -> "Syncing to server"
        DeliveryStatus.SYNCED_SERVER -> "Delivered to server"
        DeliveryStatus.DELIVERY_FAILED -> "Retry Needed"
        DeliveryStatus.EXPIRED -> "Expired"
        else -> item.deliveryStatus
    }
    Card(
        colors = CardDefaults.cardColors(containerColor = CardSurface),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier
            .fillMaxWidth()
            .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp)),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                    if (item.isSos) {
                        StatusPill(text = "SOS", color = EmergencyRed)
                    }
                    Text(
                        item.incidentType.replace("_", " "),
                        color = MainText,
                        fontWeight = FontWeight.Bold,
                        fontSize = 13.sp,
                    )
                }
                StatusPill(text = label, color = statusColor(item.deliveryStatus))
            }
            Text(item.description, color = SecondaryText, fontSize = 12.sp, maxLines = 2)
            Text(
                "${if (!item.encryptedEnvelopeJson.isNullOrBlank()) "E2E Encrypted · " else ""}${item.createdAtUtc.take(19)}",
                color = SecondaryText,
                fontSize = 10.sp,
            )
        }
    }
}

@Composable
private fun CitizenReportCard(report: CitizenReportEntity, isOffline: Boolean) {
    Card(
        colors = CardDefaults.cardColors(containerColor = CardSurface),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier
            .fillMaxWidth()
            .border(1.dp, SubtleBorder, RoundedCornerShape(14.dp)),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                    if (report.isSos) {
                        StatusPill(text = "CRITICAL SOS", color = EmergencyRed)
                    }
                    Text(
                        report.incidentType.replace("_", " "),
                        color = MainText,
                        fontWeight = FontWeight.Bold,
                        fontSize = 13.sp,
                    )
                }
                StatusPill(text = report.serverStatus.replace("_", " "), color = statusColor(report.serverStatus))
            }
            Text(report.description, color = MainText, fontSize = 12.sp)
            Text(
                "Severity: ${report.severity} · GPS: ${"%.4f".format(report.latitude)}, ${"%.4f".format(report.longitude)}",
                color = SecondaryText,
                fontSize = 11.sp,
            )
            if (report.assignedTeamSummary.isNotBlank()) {
                Text(
                    "Assigned Unit: ${report.assignedTeamSummary}",
                    color = InfoBlue,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            Text(
                "Backend Accepted · ${report.createdAtUtc.take(19)}" + if (isOffline) " (Cached)" else "",
                color = SuccessGreen,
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
    val sevColor = if (alert.severity == "EMERGENCY") EmergencyRed else WarningAmber
    Card(
        colors = CardDefaults.cardColors(containerColor = CardSurface),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier
            .fillMaxWidth()
            .border(
                if (highlighted) 2.dp else 1.dp,
                if (highlighted) EmergencyRed else SubtleBorder,
                RoundedCornerShape(14.dp),
            )
            .clickable(onClick = onClick),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(alert.title, color = MainText, fontWeight = FontWeight.Bold, fontSize = 14.sp, modifier = Modifier.weight(1f))
                StatusPill(text = alert.severity, color = sevColor)
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (verifiedNow) {
                    StatusPill(text = "ECDSA P-256 VERIFIED", color = SuccessGreen)
                } else {
                    StatusPill(text = "UNVERIFIED", color = EmergencyRed)
                }
                StatusPill(
                    text = if (isPeer) "Offline Relay" else "Direct Server",
                    color = InfoBlue,
                )
            }
            Text(alert.description, color = MainText, fontSize = 12.sp)
            Text(
                "${formatClassificationLabel(alert.recordClassification)} · ${alert.affectedArea.ifBlank { alert.regionCode }}",
                color = SecondaryText,
                fontSize = 11.sp,
            )
            Text(
                "Source: ${alert.sourceName} · Tap for authenticity details",
                color = SecondaryText,
                fontSize = 10.sp,
            )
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
        containerColor = CardSurface,
        title = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(alert.title, color = MainText, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    StatusPill(
                        text = alert.severity,
                        color = if (alert.severity == "EMERGENCY") EmergencyRed else WarningAmber,
                    )
                    if (verifiedNow) {
                        StatusPill(text = "ECDSA P-256 VERIFIED", color = SuccessGreen)
                    } else {
                        StatusPill(text = "UNVERIFIED SIGNATURE", color = EmergencyRed)
                    }
                }
            }
        },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(alert.description, color = MainText, fontSize = 13.sp)
                Text("Classification: ${formatClassificationLabel(alert.recordClassification)}", color = SecondaryText, fontSize = 11.sp)
                Text("Affected Area: ${alert.affectedArea.ifBlank { alert.regionCode }}", color = SecondaryText, fontSize = 11.sp)
                Text("Source: ${alert.sourceName}", color = SecondaryText, fontSize = 11.sp)
                Text(
                    "Channel: ${if (isPeer) "Offline Nearby Relay" else "Direct HTTPS Server"} · Expires: ${alert.effectiveUntilUtc}",
                    color = SecondaryText,
                    fontSize = 11.sp,
                )

                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(
                            if (verifiedNow) SuccessGreen.copy(alpha = 0.08f) else EmergencyRed.copy(alpha = 0.08f)
                        )
                        .border(
                            1.dp,
                            if (verifiedNow) SuccessGreen.copy(alpha = 0.35f) else EmergencyRed.copy(alpha = 0.35f),
                            RoundedCornerShape(10.dp),
                        )
                        .padding(10.dp),
                ) {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(
                            if (verifiedNow) "Cryptographic Authenticity: ECDSA P-256 VERIFIED" else "Cryptographic Authenticity: FAILED",
                            color = if (verifiedNow) SuccessGreen else EmergencyRed,
                            fontWeight = FontWeight.Bold,
                            fontSize = 11.sp,
                        )
                        Text("Algorithm: SHA256withECDSA (NIST P-256)", color = MainText, fontSize = 10.sp)
                        Text("Pinned Key SHA-256: ${spkiKeyFingerprintShort(pinnedPublicKeySpki)}", color = SecondaryText, fontSize = 10.sp)
                        Text(
                            "Signature: ${if (alert.signatureEcdsa.isBlank()) "MISSING" else "${alert.signatureEcdsa.take(28)}..."}",
                            color = SecondaryText,
                            fontSize = 10.sp,
                        )
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) {
                Text("Close", color = InfoBlue, fontWeight = FontWeight.Bold)
            }
        },
    )
}

private fun formatClassificationLabel(raw: String): String = when (raw.uppercase()) {
    "OFFICIAL_WARNING" -> "Verified Official Government Alert"
    "PREDICTED_RISK" -> "Forecast-Based Warning"
    else -> "Internal AEGIS Alert"
}

private fun statusColor(status: String): Color = when (status) {
    DeliveryStatus.SYNCED_SERVER, "RESOLVED", "VERIFIED" -> SuccessGreen
    DeliveryStatus.PEER_RECEIVED, DeliveryStatus.ACK_RECEIVED, "IN_PROGRESS" -> InfoBlue
    DeliveryStatus.QUEUED_FOR_CLOUD, DeliveryStatus.RETRY_PENDING, "DISPATCH_PENDING" -> WarningAmber
    DeliveryStatus.DELIVERY_FAILED, DeliveryStatus.EXPIRED, "CRITICAL" -> EmergencyRed
    else -> SecondaryText
}

private tailrec fun Context.findActivity(): Activity? = when (this) {
    is Activity -> this
    is ContextWrapper -> baseContext.findActivity()
    else -> null
}
