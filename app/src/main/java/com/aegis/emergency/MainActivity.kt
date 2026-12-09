package com.aegis.emergency

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import com.aegis.emergency.notifications.AlertNotificationHelper
import com.aegis.emergency.p2p.NearbyRelayManager
import com.aegis.emergency.ui.AegisAppScreen
import com.aegis.emergency.ui.theme.AEGISTheme

class MainActivity : ComponentActivity() {
    private val openAlertsTrigger = mutableIntStateOf(0)
    private val highlightedAlertId = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handleNotificationIntent(intent)
        val nearbyRelayManager = NearbyRelayManager.getInstance(applicationContext)
        enableEdgeToEdge()
        setContent {
            AEGISTheme(darkTheme = false) {
                AegisAppScreen(
                    nearbyManager = nearbyRelayManager,
                    openAlertsSignal = openAlertsTrigger.intValue,
                    highlightedAlertId = highlightedAlertId.value,
                )
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleNotificationIntent(intent)
    }

    private fun handleNotificationIntent(intent: Intent?) {
        if (intent?.getBooleanExtra(AlertNotificationHelper.EXTRA_OPEN_ALERTS, false) == true) {
            highlightedAlertId.value = intent.getStringExtra(AlertNotificationHelper.EXTRA_ALERT_ID)
            openAlertsTrigger.intValue += 1
        }
    }
}
