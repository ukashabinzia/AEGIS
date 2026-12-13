package com.aegis.emergency.data.sync

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import com.aegis.emergency.BuildConfig
import com.aegis.emergency.crypto.DeviceIdentityCrypto
import com.aegis.emergency.crypto.E2EEncryptionEngine
import com.aegis.emergency.data.auth.AuthenticatedCitizen
import com.aegis.emergency.data.auth.SecureAuthStorage
import com.aegis.emergency.data.local.AegisDatabase
import com.aegis.emergency.data.local.AlertDeliveryStatus
import com.aegis.emergency.data.local.AlertEntity
import com.aegis.emergency.data.local.CitizenReportEntity
import com.aegis.emergency.data.local.DeliveryStatus
import com.aegis.emergency.data.local.OutboxMessageEntity
import com.aegis.emergency.notifications.AlertNotificationHelper
import com.aegis.emergency.protocol.AegisAlertEnvelope
import com.aegis.emergency.protocol.AegisEnvelope
import com.aegis.emergency.protocol.AlertSignatureVerifier
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.util.UUID
import java.util.concurrent.TimeUnit

object AegisPreferences {
    private const val PREFS_NAME = "aegis_device_prefs"
    private const val KEY_DEVICE_ID = "device_id"
    private const val KEY_ALERT_PUBKEY_SPKI = "alert_pubkey_spki_b64"
    private const val KEY_RSA_PUBKEY_SPKI = "backend_rsa_pubkey_spki_b64"
    private const val KEY_RSA_KEY_ID = "backend_rsa_key_id"
    private const val KEY_AUTO_MESH = "auto_mesh_enabled"
    private const val KEY_DEVICE_KEY_REG_USER = "device_key_registered_user"

    fun getOrCreateDeviceId(context: Context): String {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val existing = prefs.getString(KEY_DEVICE_ID, null)
        if (!existing.isNullOrBlank()) return existing
        val created = "android-${UUID.randomUUID().toString().take(8)}"
        prefs.edit().putString(KEY_DEVICE_ID, created).apply()
        return created
    }

    /** Permanent automatic backend URL configured via Android BuildConfig (no manual citizen setup). */
    fun getBackendUrl(): String = BuildConfig.API_BASE_URL.trimEnd('/')

    fun getBackendRsaPublicKeySpki(context: Context): String {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        return prefs.getString(KEY_RSA_PUBKEY_SPKI, "")?.trim() ?: ""
    }

    fun getBackendRsaKeyId(context: Context): String {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        return prefs.getString(KEY_RSA_KEY_ID, "")?.trim() ?: ""
    }

    fun setVerifiedBackendRsaKey(context: Context, keyId: String, spkiB64: String) {
        if (keyId.isBlank() || spkiB64.isBlank()) return
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        prefs.edit()
            .putString(KEY_RSA_KEY_ID, keyId.trim())
            .putString(KEY_RSA_PUBKEY_SPKI, spkiB64.trim())
            .apply()
    }

    fun isAutoMeshEnabled(context: Context): Boolean {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        return prefs.getBoolean(KEY_AUTO_MESH, true)
    }

    fun setAutoMeshEnabled(context: Context, enabled: Boolean) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        prefs.edit().putBoolean(KEY_AUTO_MESH, enabled).apply()
    }

    fun isDeviceKeyRegisteredForUser(context: Context, userId: Int): Boolean {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        return prefs.getInt(KEY_DEVICE_KEY_REG_USER, -1) == userId
    }

    fun markDeviceKeyRegistered(context: Context, userId: Int) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        prefs.edit().putInt(KEY_DEVICE_KEY_REG_USER, userId).apply()
    }

    /**
     * Return the pinned backend ECDSA P-256 SPKI public key.
     * Prefers the build-time pinned production key; falls back to Trust-On-First-Use (TOFU)
     * stored key only if build-time key is blank. Never blindly trusts replacement keys.
     */
    fun getAlertPublicKeySpki(context: Context): String {
        val buildPinned = BuildConfig.PINNED_ALERT_PUBLIC_KEY_SPKI.trim()
        if (buildPinned.isNotBlank()) return buildPinned
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        return prefs.getString(KEY_ALERT_PUBKEY_SPKI, "")?.trim() ?: ""
    }

    /**
     * Trust-On-First-Use (TOFU) pinning guard: stores a public key ONLY when no pinned key
     * exists yet. Refuses to overwrite an existing pinned key with a different replacement key.
     * Returns true if the candidate matches the active pinned key (or was pinned on first use).
     */
    fun pinAlertPublicKeyIfUnset(context: Context, candidateSpkiB64: String): Boolean {
        val candidate = candidateSpkiB64.trim()
        if (candidate.isBlank()) return false
        val currentPinned = getAlertPublicKeySpki(context)
        if (currentPinned.isNotBlank()) {
            return currentPinned == candidate
        }
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        prefs.edit().putString(KEY_ALERT_PUBKEY_SPKI, candidate).apply()
        return true
    }
}

enum class BackendReachability {
    UNKNOWN,
    NO_INTERNET,
    WAKING_UP,
    REACHABLE,
    AUTH_EXPIRED,
    REQUEST_REJECTED,
    UNREACHABLE,
}

data class SyncBatchOutcome(
    val syncedCount: Int,
    val backendReachable: Boolean,
    val hasRetryablePending: Boolean,
    val message: String,
)

data class AuthActionOutcome(
    val success: Boolean,
    val user: AuthenticatedCitizen? = null,
    val error: String? = null,
)

class BackendSyncClient(private val context: Context) {
    private val authStorage = SecureAuthStorage(context)
    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .build()

    /**
     * Render cold-start-aware health probe distinguishing:
     * NO_INTERNET, WAKING_UP, REACHABLE, AUTH_EXPIRED, REQUEST_REJECTED, and UNREACHABLE.
     * Never marks UNREACHABLE on a single cold-start timeout without one bounded retry.
     */
    suspend fun probeBackendHealth(): BackendReachability = withContext(Dispatchers.IO) {
        if (!hasActiveInternet()) {
            _reachability.value = BackendReachability.NO_INTERNET
            return@withContext BackendReachability.NO_INTERNET
        }
        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/health/")
            .get()
            .build()
        for (attempt in 1..2) {
            try {
                http.newCall(req).execute().use { resp ->
                    when {
                        resp.isSuccessful -> {
                            _reachability.value = BackendReachability.REACHABLE
                            return@withContext BackendReachability.REACHABLE
                        }
                        resp.code == 401 -> {
                            _reachability.value = BackendReachability.AUTH_EXPIRED
                            return@withContext BackendReachability.AUTH_EXPIRED
                        }
                        resp.code in 502..504 && attempt == 1 -> {
                            _reachability.value = BackendReachability.WAKING_UP
                        }
                        resp.code in 400..499 -> {
                            _reachability.value = BackendReachability.REQUEST_REJECTED
                            return@withContext BackendReachability.REQUEST_REJECTED
                        }
                        else -> {
                            _reachability.value = BackendReachability.UNREACHABLE
                            return@withContext BackendReachability.UNREACHABLE
                        }
                    }
                }
            } catch (_: Exception) {
                if (attempt == 1) {
                    _reachability.value = BackendReachability.WAKING_UP
                    delay(2_000L)
                } else {
                    _reachability.value = BackendReachability.UNREACHABLE
                    return@withContext BackendReachability.UNREACHABLE
                }
            }
        }
        _reachability.value
    }

    private val jsonMedia = "application/json; charset=utf-8".toMediaType()

    private fun Request.Builder.withAuthHeader(): Request.Builder {
        val token = authStorage.getToken()
        if (!token.isNullOrBlank()) {
            header("Authorization", "Token $token")
        }
        return this
    }

    fun hasActiveInternet(): Boolean {
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val net = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(net) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
    }

    suspend fun login(username: String, password: String): AuthActionOutcome =
        withContext(Dispatchers.IO) {
            if (!hasActiveInternet()) {
                return@withContext AuthActionOutcome(false, error = "No internet connection available.")
            }
            val body = JSONObject().apply {
                put("username", username.trim())
                put("password", password)
                put("expected_role", "CITIZEN")
            }.toString()
            val req = Request.Builder()
                .url("${AegisPreferences.getBackendUrl()}/auth/mobile/login/")
                .post(body.toRequestBody(jsonMedia))
                .build()
            try {
                http.newCall(req).execute().use { resp ->
                    val raw = resp.body?.string() ?: "{}"
                    val json = JSONObject(raw)
                    if (!resp.isSuccessful) {
                        authStorage.clearSession()
                        val fallbackMsg = if (resp.code == 403) {
                            "This account is not authorized to use the Citizen App. Please use the Admin Portal."
                        } else {
                            "Invalid username or password."
                        }
                        return@use AuthActionOutcome(
                            false,
                            error = json.optString("detail", fallbackMsg),
                        )
                    }
                    _reachability.value = BackendReachability.REACHABLE
                    val role = json.optString("role", "").uppercase()
                    if (role != "CITIZEN") {
                        authStorage.clearSession()
                        return@use AuthActionOutcome(
                            false,
                            error = "This account is not authorized to use the Citizen App. Please use the Admin Portal.",
                        )
                    }
                    val token = json.getString("token")
                    val u = json.getJSONObject("user")
                    val citizen = AuthenticatedCitizen(
                        userId = u.optInt("id", 0),
                        username = u.getString("username"),
                        fullName = u.optString("full_name", u.getString("username")),
                        role = role,
                    )
                    authStorage.saveSession(token, citizen)
                    AuthActionOutcome(true, user = citizen)
                }
            } catch (e: Exception) {
                _reachability.value = BackendReachability.UNREACHABLE
                AuthActionOutcome(false, error = "Unable to reach AEGIS server: ${e.message ?: "network error"}")
            }
        }

    /**
     * Register this phone's non-exportable AndroidKeyStore ECDSA P-256 public key with the
     * backend under the authenticated user's session, and fetch & verify the backend's
     * ECDSA-signed RSA-3072 encryption public key bundle.
     */
    suspend fun bootstrapDeviceCryptoIdentity(): Boolean = withContext(Dispatchers.IO) {
        if (!hasActiveInternet()) return@withContext false
        val user = authStorage.getUser() ?: return@withContext false
        val deviceId = AegisPreferences.getOrCreateDeviceId(context)
        var registered = AegisPreferences.isDeviceKeyRegisteredForUser(context, user.userId)
        try {
            val pubKeySpki = DeviceIdentityCrypto.getPublicKeySpkiBase64()
            val body = JSONObject().apply {
                put("device_id", deviceId)
                put("public_key_spki_b64", pubKeySpki)
                put("device_label", "${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL}".take(120))
            }.toString()
            val req = Request.Builder()
                .url("${AegisPreferences.getBackendUrl()}/auth/devices/register/")
                .withAuthHeader()
                .post(body.toRequestBody(jsonMedia))
                .build()
            http.newCall(req).execute().use { resp ->
                if (resp.isSuccessful) {
                    AegisPreferences.markDeviceKeyRegistered(context, user.userId)
                    registered = true
                }
            }
        } catch (_: Exception) {
        }
        val rsaOk = fetchAndVerifyBackendRsaKey()
        registered && rsaOk
    }

    /**
     * Fetch the backend's RSA-3072 encryption public key from /api/v1/crypto/keys/ and
     * cryptographically verify its ECDSA P-256 signature against our BuildConfig-pinned
     * backend signing key before trusting or caching it.
     */
    suspend fun fetchAndVerifyBackendRsaKey(): Boolean = withContext(Dispatchers.IO) {
        if (!hasActiveInternet()) {
            return@withContext AegisPreferences.getBackendRsaPublicKeySpki(context).isNotBlank()
        }
        val pinnedSigningKey = AegisPreferences.getAlertPublicKeySpki(context)
        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/crypto/keys/")
            .get()
            .build()
        return@withContext try {
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@use AegisPreferences.getBackendRsaPublicKeySpki(context).isNotBlank()
                val json = JSONObject(resp.body?.string() ?: "{}")
                val rsaKeyId = json.optString("rsa_key_id", "")
                val rsaSpki = json.optString("rsa_public_key_spki_b64", "")
                val bundleSig = json.optString("bundle_signature_ecdsa", "")
                val verified = E2EEncryptionEngine.verifySignedRsaKeyBundle(
                    rsaKeyId = rsaKeyId,
                    rsaPublicKeySpkiB64 = rsaSpki,
                    bundleSignatureEcdsaB64 = bundleSig,
                    pinnedAlertPublicKeySpkiB64 = pinnedSigningKey,
                )
                if (verified) {
                    AegisPreferences.setVerifiedBackendRsaKey(context, rsaKeyId, rsaSpki)
                    true
                } else {
                    false
                }
            }
        } catch (_: Exception) {
            AegisPreferences.getBackendRsaPublicKeySpki(context).isNotBlank()
        }
    }

    /**
     * Create an end-to-end RSA-3072 + AES-256-GCM encrypted and ECDSA P-256 signed envelope
     * (AEGIS-E2E-2.0) when verified backend RSA public key is cached; gracefully falls back to
     * AEGIS-DTN-1.0 only if the device has never synced keys while online yet.
     */
    fun createProtectedCitizenEnvelope(
        user: AuthenticatedCitizen,
        incidentType: String,
        description: String,
        latitude: Double,
        longitude: Double,
        isSos: Boolean,
        reportedUrgency: String = if (isSos) "CRITICAL" else "MEDIUM",
    ): AegisEnvelope {
        val deviceId = AegisPreferences.getOrCreateDeviceId(context)
        val messageType = if (isSos) "SOS_REPORT" else "INCIDENT_REPORT"
        val priority = if (isSos) "CRITICAL" else reportedUrgency
        val messageId = UUID.randomUUID().toString()
        val incidentId = UUID.randomUUID().toString()
        val now = Instant.now()
        val createdAtUtc = now.toString()
        val expiresAtUtc = now.plusSeconds(72L * 3600L).toString()

        val rsaPub = AegisPreferences.getBackendRsaPublicKeySpki(context)
        val rsaKeyId = AegisPreferences.getBackendRsaKeyId(context)

        val encryptedJson: String? = if (rsaPub.isNotBlank() && rsaKeyId.isNotBlank() && user.userId > 0) {
            try {
                val plaintextObj = JSONObject().apply {
                    put("incident_type", incidentType)
                    put("description", description)
                    put("latitude", latitude)
                    put("longitude", longitude)
                    put("reported_urgency", priority)
                    put("reported_at", createdAtUtc)
                    put("is_sos", isSos)
                }.toString()

                val hybrid = E2EEncryptionEngine.encryptHybrid(
                    plaintextJson = plaintextObj,
                    messageId = messageId,
                    originalDeviceId = deviceId,
                    backendRsaPublicKeySpkiB64 = rsaPub,
                )

                val canonical = E2EEncryptionEngine.buildCanonicalCitizenEnvelope(
                    protocolVersion = E2EEncryptionEngine.E2E_PROTOCOL_VERSION,
                    messageId = messageId,
                    originalUserId = user.userId,
                    originalDeviceId = deviceId,
                    incidentId = incidentId,
                    messageType = messageType,
                    incidentCategory = incidentType,
                    originalPayloadHashHex = hybrid.originalPayloadHashHex,
                    createdAtUtc = createdAtUtc,
                    expiresAtUtc = expiresAtUtc,
                )
                val senderSig = DeviceIdentityCrypto.signCanonical(canonical)

                JSONObject().apply {
                    put("protocol_version", E2EEncryptionEngine.E2E_PROTOCOL_VERSION)
                    put("message_id", messageId)
                    put("original_user_id", user.userId)
                    put("original_device_id", deviceId)
                    put("incident_id", incidentId)
                    put("message_type", messageType)
                    put("incident_category", incidentType)
                    put("original_payload_hash", hybrid.originalPayloadHashHex)
                    put("created_at", createdAtUtc)
                    put("expires_at", expiresAtUtc)
                    put("rsa_key_id", rsaKeyId)
                    put("wrapped_aes_key_rsa_oaep", hybrid.wrappedAesKeyRsaOaepB64)
                    put("aes_iv_b64", hybrid.aesIvB64)
                    put("encrypted_payload_b64", hybrid.encryptedPayloadB64)
                    put("sender_signature_ecdsa", senderSig)
                    put("relay_hops", JSONArray())
                }.toString()
            } catch (_: Exception) {
                null
            }
        } else {
            null
        }

        return AegisEnvelope.createNewSos(
            originDeviceId = deviceId,
            incidentType = incidentType,
            description = description,
            latitude = latitude,
            longitude = longitude,
            priority = priority,
            messageType = messageType,
            isSos = isSos,
            encryptedEnvelopeJson = encryptedJson,
            messageId = messageId,
            createdAtUtc = createdAtUtc,
            expiresAtUtc = expiresAtUtc,
        )
    }

    suspend fun registerCitizen(
        username: String,
        password: String,
        fullName: String,
        email: String,
    ): AuthActionOutcome = withContext(Dispatchers.IO) {
        if (!hasActiveInternet()) {
            return@withContext AuthActionOutcome(false, error = "No internet connection available.")
        }
        val body = JSONObject().apply {
            put("username", username.trim())
            put("password", password)
            put("full_name", fullName.trim())
            put("email", email.trim())
        }.toString()
        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/auth/mobile/register/")
            .post(body.toRequestBody(jsonMedia))
            .build()
        try {
            http.newCall(req).execute().use { resp ->
                val raw = resp.body?.string() ?: "{}"
                val json = JSONObject(raw)
                if (!resp.isSuccessful) {
                    return@use AuthActionOutcome(
                        false,
                        error = json.optString("detail", "Registration failed."),
                    )
                }
                _reachability.value = BackendReachability.REACHABLE
                val token = json.getString("token")
                val u = json.getJSONObject("user")
                val citizen = AuthenticatedCitizen(
                    userId = u.optInt("id", 0),
                    username = u.getString("username"),
                    fullName = u.optString("full_name", u.getString("username")),
                    role = json.optString("role", "CITIZEN"),
                )
                authStorage.saveSession(token, citizen)
                AuthActionOutcome(true, user = citizen)
            }
        } catch (e: Exception) {
            _reachability.value = BackendReachability.UNREACHABLE
            AuthActionOutcome(false, error = "Unable to reach AEGIS server: ${e.message ?: "network error"}")
        }
    }

    /** Verifies persisted token against server when online; clears session on 401/expired or non-CITIZEN role. */
    suspend fun verifySessionIfOnline(): AuthenticatedCitizen? = withContext(Dispatchers.IO) {
        val localUser = authStorage.getUser() ?: return@withContext null
        if (localUser.role.uppercase() != "CITIZEN") {
            authStorage.clearSession()
            return@withContext null
        }
        if (!hasActiveInternet()) return@withContext localUser
        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/auth/me/")
            .withAuthHeader()
            .get()
            .build()
        return@withContext try {
            http.newCall(req).execute().use { resp ->
                if (resp.code == 401 || resp.code == 403) {
                    authStorage.clearSession()
                    return@use null
                }
                if (!resp.isSuccessful) return@use localUser
                _reachability.value = BackendReachability.REACHABLE
                val json = JSONObject(resp.body?.string() ?: "{}")
                val serverRole = json.optString("role", "").uppercase()
                if (!json.optBoolean("is_authenticated", false) || serverRole != "CITIZEN") {
                    authStorage.clearSession()
                    return@use null
                }
                localUser
            }
        } catch (_: Exception) {
            // Preserve offline authenticated usability when backend is unreachable
            localUser
        }
    }

    suspend fun logout() = withContext(Dispatchers.IO) {
        val token = authStorage.getToken()
        if (!token.isNullOrBlank() && hasActiveInternet()) {
            try {
                val req = Request.Builder()
                    .url("${AegisPreferences.getBackendUrl()}/auth/mobile/logout/")
                    .header("Authorization", "Token $token")
                    .post("{}".toRequestBody(jsonMedia))
                    .build()
                http.newCall(req).execute().close()
            } catch (_: Exception) {
            }
        }
        authStorage.clearSession()
        AegisDatabase.getInstance(context).aegisDao().clearCitizenReports()
    }

    /**
     * Return the pinned backend ECDSA P-256 public key (SPKI Base64).
     * Never blindly trusts a replacement key from the network: if a key is already pinned
     * (either via BuildConfig or TOFU), any mismatched network key is rejected and the pinned key stands.
     */
    suspend fun fetchAndPinAlertPublicKey(): String = withContext(Dispatchers.IO) {
        val existingPinned = AegisPreferences.getAlertPublicKeySpki(context)
        if (!hasActiveInternet()) return@withContext existingPinned
        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/monitoring/alerts/public-key/")
            .get()
            .build()
        return@withContext try {
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@use existingPinned
                val json = JSONObject(resp.body?.string() ?: "{}")
                val fetchedKey = json.optString("public_key_spki_b64", "").trim()
                if (fetchedKey.isNotBlank()) {
                    AegisPreferences.pinAlertPublicKeyIfUnset(context, fetchedKey)
                }
                AegisPreferences.getAlertPublicKeySpki(context)
            }
        } catch (_: Exception) {
            existingPinned
        }
    }

    /** Fetch authenticated citizen's own server-tracked reports (strictly ownership-filtered by backend). */
    suspend fun fetchMySubmittedReports(): Int = withContext(Dispatchers.IO) {
        if (!hasActiveInternet() || authStorage.getToken().isNullOrBlank()) return@withContext 0
        val dao = AegisDatabase.getInstance(context).aegisDao()
        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/incidents/")
            .withAuthHeader()
            .get()
            .build()
        return@withContext try {
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return@use 0
                _reachability.value = BackendReachability.REACHABLE
                val root = JSONObject(resp.body?.string() ?: "{}")
                val results = root.optJSONArray("results") ?: JSONArray()
                val nowMs = System.currentTimeMillis()
                val entities = buildList {
                    for (i in 0 until results.length()) {
                        val obj = results.getJSONObject(i)
                        val activeAsn = obj.optJSONObject("active_assignment")
                        val teamSummary = if (activeAsn != null) {
                            val code = activeAsn.optString("team_code", "")
                            val st = activeAsn.optString("status", "")
                            val stName = activeAsn.optString("station_name", "")
                            if (stName.isNotBlank()) "$code ($st · $stName)" else "$code ($st)"
                        } else {
                            ""
                        }
                        add(
                            CitizenReportEntity(
                                incidentId = obj.getString("id"),
                                incidentType = obj.optString("incident_type", "OTHER"),
                                description = obj.optString("description", ""),
                                latitude = obj.optDouble("latitude", 0.0),
                                longitude = obj.optDouble("longitude", 0.0),
                                severity = obj.optString("severity", "MEDIUM"),
                                priorityScore = obj.optInt("priority_score", 50),
                                serverStatus = obj.optString("status", "REPORTED"),
                                source = obj.optString("source", "ONLINE"),
                                assignedTeamSummary = teamSummary,
                                isSos = obj.optBoolean("is_sos", false),
                                createdAtUtc = obj.optString("created_at", ""),
                                syncedAtEpochMs = nowMs,
                            )
                        )
                    }
                }
                dao.upsertCitizenReports(entities)
                entities.size
            }
        } catch (_: Exception) {
            0
        }
    }

    /** Fetch active admin-issued signed alerts from backend, verify ECDSA signature, and persist in Room. */
    suspend fun fetchAndStoreActiveAlerts(): Int = withContext(Dispatchers.IO) {
        if (!hasActiveInternet()) return@withContext 0
        val pubKey = fetchAndPinAlertPublicKey()
        val dao = AegisDatabase.getInstance(context).aegisDao()
        val deviceId = AegisPreferences.getOrCreateDeviceId(context)
        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/monitoring/alerts/")
            .withAuthHeader()
            .get()
            .build()

        return@withContext try {
            http.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) {
                    _reachability.value = BackendReachability.UNREACHABLE
                    return@use 0
                }
                _reachability.value = BackendReachability.REACHABLE
                val root = JSONObject(resp.body?.string() ?: "{}")
                val results = root.optJSONArray("results") ?: JSONArray()
                var stored = 0
                for (i in 0 until results.length()) {
                    val item = results.getJSONObject(i)
                    val alertId = item.getString("id")
                    val sigHmac = item.optString("signature_hmac", "")
                    val sigEcdsa = item.optString("signature_ecdsa", "")
                    val alreadyStored = dao.hasAlert(alertId)
                    val verified = AlertSignatureVerifier.verify(
                        canonicalPayload = AlertSignatureVerifier.buildCanonicalPayload(
                            alertId = alertId,
                            recordClassification = item.optString("record_classification", "INTERNAL_ALERT"),
                            hazardType = item.optString("hazard_type", "PUBLIC_SAFETY"),
                            severity = item.optString("severity", "WARNING"),
                            title = item.getString("title"),
                            description = item.getString("description"),
                            affectedArea = item.optString("affected_area", item.optString("region_code", "")),
                            regionCode = item.optString("region_code", ""),
                            sourceName = item.optString("source_name", "AEGIS Operations"),
                            effectiveUntilUtc = item.getString("effective_until"),
                            ttlHops = item.optInt("ttl_hops", 5),
                        ),
                        signatureEcdsaB64 = sigEcdsa,
                        publicKeySpkiB64 = pubKey,
                    )
                    if (!verified) {
                        // Reject unsigned, tampered, or wrong-key alerts — never store or notify
                        continue
                    }
                    val entity = AlertEntity(
                        alertId = alertId,
                        title = item.getString("title"),
                        description = item.getString("description"),
                        hazardType = item.optString("hazard_type", "PUBLIC_SAFETY"),
                        severity = item.optString("severity", "WARNING"),
                        recordClassification = item.optString("record_classification", "INTERNAL_ALERT"),
                        affectedArea = item.optString("affected_area", item.optString("region_code", "")),
                        regionCode = item.optString("region_code", ""),
                        sourceName = item.optString("source_name", "AEGIS Operations"),
                        effectiveFromUtc = item.optString("effective_from", Instant.now().toString()),
                        effectiveUntilUtc = item.getString("effective_until"),
                        hopCount = 0,
                        ttlHops = item.optInt("ttl_hops", 5),
                        hopTraceCsv = deviceId,
                        signatureHmac = sigHmac,
                        signatureEcdsa = sigEcdsa,
                        cryptographicallyVerified = true,
                        deliveryStatus = AlertDeliveryStatus.ALERT_RECEIVED_SERVER,
                        sourceChannel = "SERVER",
                    )
                    if (entity.toAlertEnvelope().isExpired()) {
                        continue
                    }
                    dao.upsertAlert(entity)
                    if (!alreadyStored) {
                        AlertNotificationHelper.notifyNewAlert(
                            context = context,
                            alertId = alertId,
                            title = entity.title,
                            severity = entity.severity,
                            description = entity.description,
                            viaNearbyPeer = false,
                            alreadyStoredInRoom = false,
                            isExpired = false,
                        )
                        postAlertReceipt(
                            alertId = alertId,
                            eventType = AlertDeliveryStatus.ALERT_RECEIVED_SERVER,
                            hopCount = 0,
                            detail = "Fetched ECDSA-signed alert directly from AEGIS backend.",
                        )
                    }
                    stored++
                }
                stored
            }
        } catch (_: Exception) {
            _reachability.value = BackendReachability.UNREACHABLE
            0
        }
    }

    fun postAlertReceipt(
        alertId: String,
        eventType: String,
        hopCount: Int = 0,
        viaPeerDeviceId: String = "",
        detail: String = "",
    ) {
        if (!hasActiveInternet()) return
        val deviceId = AegisPreferences.getOrCreateDeviceId(context)
        val payload = JSONObject().apply {
            put("device_id", deviceId)
            put("via_peer_device_id", viaPeerDeviceId)
            put("event_type", eventType)
            put("hop_count", hopCount)
            put("detail", detail)
        }.toString()
        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/monitoring/alerts/$alertId/receipt/")
            .withAuthHeader()
            .post(payload.toRequestBody(jsonMedia))
            .build()
        try {
            http.newCall(req).execute().close()
        } catch (_: Exception) {
        }
    }

    suspend fun syncPendingBatch(manualTrigger: Boolean = false): SyncBatchOutcome =
        withContext(Dispatchers.IO) {
            // Process-wide Mutex prevents concurrent NetworkCallback + WorkManager + UI duplicate POSTs
            syncMutex.withLock {
                val dao = AegisDatabase.getInstance(context).aegisDao()
                dao.recoverInterruptedSyncing()
                if (manualTrigger) {
                    dao.rearmFailedForCloudRetry()
                }

                val pending = dao.getPendingForCloudSync()
                if (pending.isEmpty()) {
                    return@withLock SyncBatchOutcome(
                        syncedCount = 0,
                        backendReachable = _reachability.value == BackendReachability.REACHABLE,
                        hasRetryablePending = false,
                        message = "All messages synced.",
                    )
                }
                if (!hasActiveInternet()) {
                    _reachability.value = BackendReachability.NO_INTERNET
                    return@withLock SyncBatchOutcome(
                        syncedCount = 0,
                        backendReachable = false,
                        hasRetryablePending = true,
                        message = "Waiting for internet connection.",
                    )
                }

                val carrierId = AegisPreferences.getOrCreateDeviceId(context)
                val messagesArray = JSONArray()
                val validPending = mutableListOf<OutboxMessageEntity>()
                val nowMs = System.currentTimeMillis()

                for (item in pending) {
                    val env = item.toEnvelope()
                    if (env.isExpired()) {
                        dao.updateDeliveryStatus(
                            messageId = item.messageId,
                            status = DeliveryStatus.EXPIRED,
                            error = "Envelope expired before cloud sync",
                        )
                        continue
                    }
                    if (!manualTrigger && item.deliveryStatus == DeliveryStatus.DELIVERY_FAILED) {
                        continue
                    }
                    dao.updateDeliveryStatus(
                        messageId = item.messageId,
                        status = DeliveryStatus.SYNCING_SERVER,
                        error = null,
                    )
                    dao.recordAttempt(item.messageId, nowMs)
                    validPending.add(item)
                    messagesArray.put(env.toBackendSyncMessage(carrierId))
                }

                if (validPending.isEmpty()) {
                    return@withLock SyncBatchOutcome(
                        syncedCount = 0,
                        backendReachable = _reachability.value == BackendReachability.REACHABLE,
                        hasRetryablePending = false,
                        message = "No eligible messages ready for cloud sync.",
                    )
                }

                val bodyJson = JSONObject().apply { put("messages", messagesArray) }.toString()
                val url = "${AegisPreferences.getBackendUrl()}/sync/batch/"
                val req = Request.Builder()
                    .url(url)
                    .withAuthHeader()
                    .post(bodyJson.toRequestBody(jsonMedia))
                    .build()

                return@withLock try {
                    http.newCall(req).execute().use { resp ->
                        if (!resp.isSuccessful) {
                            _reachability.value = when {
                                resp.code == 401 -> BackendReachability.AUTH_EXPIRED
                                resp.code in 502..504 -> BackendReachability.WAKING_UP
                                resp.code in 400..499 -> BackendReachability.REQUEST_REJECTED
                                else -> BackendReachability.UNREACHABLE
                            }
                            val anyRetryable = markBatchFailure(
                                dao = dao,
                                items = validPending,
                                errorMsg = "Backend returned HTTP ${resp.code}",
                                nowMs = nowMs,
                            )
                            return@use SyncBatchOutcome(
                                syncedCount = 0,
                                backendReachable = false,
                                hasRetryablePending = anyRetryable,
                                message = "Backend temporarily unavailable (HTTP ${resp.code}); queued for automatic retry.",
                            )
                        }

                        _reachability.value = BackendReachability.REACHABLE
                        val root = JSONObject(resp.body?.string() ?: "{}")
                        val results = root.optJSONArray("results") ?: JSONArray()
                        val acceptedAt = Instant.now().toString()
                        var syncedCount = 0
                        var retryableRemaining = false

                        for (i in 0 until results.length()) {
                            val r = results.getJSONObject(i)
                            val msgId = r.getString("message_id")
                            val procStatus = r.optString("processing_status")
                            val incId = if (r.isNull("incident_id")) null else r.optString("incident_id")
                            if (procStatus == "ACCEPTED" || procStatus == "DUPLICATE") {
                                dao.updateDeliveryStatus(
                                    messageId = msgId,
                                    status = DeliveryStatus.SYNCED_SERVER,
                                    incidentId = incId,
                                    error = null,
                                    serverAcceptedAtUtc = acceptedAt,
                                    nextRetryEpochMs = null,
                                )
                                dao.markServerAcked(msgId)
                                syncedCount++
                            } else {
                                val current = dao.getMessageById(msgId)
                                val nextAttempt = (current?.retryCount ?: 0) + 1
                                val (status, nextDelayMs) = nextCloudRetryState(nextAttempt)
                                if (status != DeliveryStatus.DELIVERY_FAILED) retryableRemaining = true
                                dao.recordRetryFailure(
                                    messageId = msgId,
                                    status = status,
                                    error = r.optString("errors", "Backend validation failed"),
                                    nextRetryEpochMs = nextDelayMs?.let { nowMs + it },
                                    attemptAt = nowMs,
                                )
                            }
                        }

                        emitLiveTelemetry(
                            eventType = "GATEWAY_BATCH_SYNC",
                            detail = "Synced $syncedCount/${validPending.size} offline message(s) to backend.",
                            internetOnline = true,
                        )
                        SyncBatchOutcome(
                            syncedCount = syncedCount,
                            backendReachable = true,
                            hasRetryablePending = retryableRemaining,
                            message = "Delivered $syncedCount/${validPending.size} message(s) to server.",
                        )
                    }
                } catch (e: Exception) {
                    _reachability.value = if (hasActiveInternet()) BackendReachability.WAKING_UP else BackendReachability.NO_INTERNET
                    val reason = e.message ?: "network timeout"
                    val anyRetryable = markBatchFailure(
                        dao = dao,
                        items = validPending,
                        errorMsg = "Sync retry scheduled: $reason",
                        nowMs = nowMs,
                    )
                    SyncBatchOutcome(
                        syncedCount = 0,
                        backendReachable = false,
                        hasRetryablePending = anyRetryable,
                        message = "Waiting for server response — queued for automatic retry.",
                    )
                }
            }
        }

    private suspend fun markBatchFailure(
        dao: com.aegis.emergency.data.local.AegisDao,
        items: List<OutboxMessageEntity>,
        errorMsg: String,
        nowMs: Long,
    ): Boolean {
        var anyRetryable = false
        for (item in items) {
            val nextAttempt = item.retryCount + 1
            val (status, nextDelayMs) = nextCloudRetryState(nextAttempt)
            if (status != DeliveryStatus.DELIVERY_FAILED) anyRetryable = true
            dao.recordRetryFailure(
                messageId = item.messageId,
                status = status,
                error = errorMsg,
                nextRetryEpochMs = nextDelayMs?.let { nowMs + it },
                attemptAt = nowMs,
            )
        }
        return anyRetryable
    }

    /** Emit strictly separated LIVE_DEVICE telemetry to /api/v1/network/telemetry/. */
    fun emitLiveTelemetry(
        eventType: String,
        detail: String,
        peerDeviceId: String = "",
        messageId: String = "",
        hopCount: Int = 0,
        internetOnline: Boolean = hasActiveInternet(),
    ) {
        if (!internetOnline) return
        val deviceId = AegisPreferences.getOrCreateDeviceId(context)
        val payload = JSONObject().apply {
            put("event_scope", "LIVE_DEVICE")
            put("device_id", deviceId)
            put("peer_device_id", peerDeviceId)
            put("message_id", messageId)
            put("event_type", eventType)
            put("hop_count", hopCount)
            put("ttl_hops", 5)
            put("internet_online", internetOnline)
            put("detail", detail)
        }.toString()

        val req = Request.Builder()
            .url("${AegisPreferences.getBackendUrl()}/network/telemetry/")
            .withAuthHeader()
            .post(payload.toRequestBody(jsonMedia))
            .build()
        try {
            http.newCall(req).execute().close()
        } catch (_: Exception) {
        }
    }

    companion object {
        private val syncMutex = Mutex()
        const val MAX_CLOUD_RETRIES = 5
        private val CLOUD_BACKOFF_MS = longArrayOf(
            30_000L,
            60_000L,
            120_000L,
            240_000L,
            300_000L,
        )

        private val _reachability = MutableStateFlow(BackendReachability.UNKNOWN)
        val reachability: StateFlow<BackendReachability> = _reachability

        fun nextCloudRetryState(attemptNumber: Int): Pair<String, Long?> {
            if (attemptNumber >= MAX_CLOUD_RETRIES) {
                return DeliveryStatus.DELIVERY_FAILED to null
            }
            val delayMs = CLOUD_BACKOFF_MS[(attemptNumber - 1).coerceIn(0, CLOUD_BACKOFF_MS.lastIndex)]
            val status = if (attemptNumber == 1) {
                DeliveryStatus.QUEUED_FOR_CLOUD
            } else {
                DeliveryStatus.RETRY_PENDING
            }
            return status to delayMs
        }
    }
}

fun OutboxMessageEntity.toEnvelope(): AegisEnvelope = AegisEnvelope(
    messageId = messageId,
    originDeviceId = originDeviceId,
    messageType = messageType,
    priority = priority,
    createdAtUtc = createdAtUtc,
    expiresAtUtc = expiresAtUtc,
    hopCount = hopCount,
    ttlHops = ttlHops,
    hopTrace = hopTraceCsv.split(",").filter { it.isNotBlank() },
    incidentType = incidentType,
    description = description,
    latitude = latitude,
    longitude = longitude,
    isSos = isSos,
    encryptedEnvelopeJson = encryptedEnvelopeJson,
)

fun AegisEnvelope.toOutboxEntity(status: String): OutboxMessageEntity = OutboxMessageEntity(
    messageId = messageId,
    originDeviceId = originDeviceId,
    incidentType = incidentType,
    description = description,
    latitude = latitude,
    longitude = longitude,
    priority = priority,
    hopCount = hopCount,
    ttlHops = ttlHops,
    hopTraceCsv = hopTrace.joinToString(","),
    createdAtUtc = createdAtUtc,
    expiresAtUtc = expiresAtUtc,
    deliveryStatus = status,
    messageType = messageType,
    isSos = isSos,
    encryptedEnvelopeJson = encryptedEnvelopeJson,
)

fun AlertEntity.toAlertEnvelope(): AegisAlertEnvelope = AegisAlertEnvelope(
    alertId = alertId,
    title = title,
    description = description,
    hazardType = hazardType,
    severity = severity,
    recordClassification = recordClassification,
    affectedArea = affectedArea,
    regionCode = regionCode,
    sourceName = sourceName,
    effectiveFromUtc = effectiveFromUtc,
    effectiveUntilUtc = effectiveUntilUtc,
    hopCount = hopCount,
    ttlHops = ttlHops,
    hopTrace = hopTraceCsv.split(",").filter { it.isNotBlank() },
    signatureHmac = signatureHmac,
    signatureEcdsa = signatureEcdsa,
)
