package com.aegis.emergency

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.aegis.emergency.p2p.NearbyRelayManager
import com.aegis.emergency.ui.AegisAppScreen
import com.aegis.emergency.ui.theme.AEGISTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val nearbyRelayManager = NearbyRelayManager.getInstance(applicationContext)
        enableEdgeToEdge()
        setContent {
            AEGISTheme(darkTheme = true) {
                AegisAppScreen(nearbyManager = nearbyRelayManager)
            }
        }
    }
}
