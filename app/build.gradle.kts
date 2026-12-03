plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.ksp)
}

android {
    namespace = "com.aegis.emergency"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "com.aegis.emergency"
        minSdk = 26
        targetSdk = 37
        versionCode = 2
        versionName = "1.0.0"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    val configuredApiUrl = (project.findProperty("AEGIS_API_BASE_URL") as String?)
        ?.trim()
        ?.trimEnd('/')
    val prodApiUrl = "https://aegis-emergency-response-zu5k.onrender.com/api/v1"
    val configuredPinnedPubKey = (project.findProperty("AEGIS_ALERT_PUBLIC_KEY_SPKI") as String?)?.trim()
    val prodPinnedPubKey =
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEu0T0GVq5cg5WmbrugleTjjr4i3iv2BFhvg+cQm056qN2+9Qz077LRpj1kRVw8zmGNw7wUbHfiqX67zu+2ILMRQ=="
    val activePinnedPubKey = configuredPinnedPubKey ?: prodPinnedPubKey

    buildTypes {
        debug {
            val debugUrl = configuredApiUrl ?: prodApiUrl
            buildConfigField("String", "API_BASE_URL", "\"$debugUrl\"")
            buildConfigField("String", "PINNED_ALERT_PUBLIC_KEY_SPKI", "\"$activePinnedPubKey\"")
        }
        release {
            val releaseUrl = configuredApiUrl ?: prodApiUrl
            buildConfigField("String", "API_BASE_URL", "\"$releaseUrl\"")
            buildConfigField("String", "PINNED_ALERT_PUBLIC_KEY_SPKI", "\"$activePinnedPubKey\"")
            optimization {
                enable = false
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)

    // AEGIS Offline-First Storage, Gateway Sync, Location & Nearby Connections
    implementation(libs.androidx.room.runtime)
    implementation(libs.androidx.room.ktx)
    ksp(libs.androidx.room.compiler)
    implementation(libs.androidx.work.runtime.ktx)
    implementation(libs.okhttp)
    implementation(libs.play.services.nearby)
    implementation(libs.play.services.location)

    testImplementation(libs.junit)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
    debugImplementation(libs.androidx.compose.ui.tooling)
}
