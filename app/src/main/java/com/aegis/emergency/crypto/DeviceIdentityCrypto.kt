package com.aegis.emergency.crypto

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.nio.charset.StandardCharsets
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.util.Base64

/**
 * Hardware/AndroidKeyStore-backed non-exportable ECDSA P-256 device identity keypair.
 *
 * - Private signing key never leaves AndroidKeyStore.
 * - Only the X.509 SPKI public key is exported and registered with the AEGIS backend
 *   through an authenticated user session.
 * - Used to sign canonical citizen emergency envelopes and intermediate relay metadata.
 */
object DeviceIdentityCrypto {
    private const val KEYSTORE_PROVIDER = "AndroidKeyStore"
    private const val KEY_ALIAS = "aegis_citizen_ecdsa_p256_v1"

    private fun getOrCreateKeyPair(): KeyPair {
        val ks = KeyStore.getInstance(KEYSTORE_PROVIDER).apply { load(null) }
        val existingPrivate = ks.getKey(KEY_ALIAS, null) as? PrivateKey
        val existingCert = ks.getCertificate(KEY_ALIAS)
        if (existingPrivate != null && existingCert != null) {
            return KeyPair(existingCert.publicKey, existingPrivate)
        }

        val kpg = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, KEYSTORE_PROVIDER)
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY,
        )
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .build()
        kpg.initialize(spec)
        return kpg.generateKeyPair()
    }

    /** Export X.509 SPKI Base64 public key for backend registration. */
    fun getPublicKeySpkiBase64(): String {
        val pubBytes = getOrCreateKeyPair().public.encoded
        return Base64.getEncoder().encodeToString(pubBytes)
    }

    /** Sign a canonical UTF-8 string using the non-exportable AndroidKeyStore ECDSA P-256 private key. */
    fun signCanonical(canonicalPayload: String): String {
        val privateKey = getOrCreateKeyPair().private
        val signer = Signature.getInstance("SHA256withECDSA")
        signer.initSign(privateKey)
        signer.update(canonicalPayload.toByteArray(StandardCharsets.UTF_8))
        return Base64.getEncoder().encodeToString(signer.sign())
    }

    /** Short readable SHA-256 fingerprint of this device's public signing key. */
    fun getKeyFingerprintShort(): String {
        return try {
            val spki = getPublicKeySpkiBase64()
            val digest = MessageDigest.getInstance("SHA-256")
                .digest(spki.toByteArray(StandardCharsets.UTF_8))
            digest.take(8).joinToString(":") { "%02X".format(it) }
        } catch (_: Exception) {
            "UNAVAILABLE"
        }
    }
}
