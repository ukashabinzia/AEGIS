package com.aegis.emergency.data.local

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase

@Database(
    entities = [
        OutboxMessageEntity::class,
        SeenMessageEntity::class,
        AlertEntity::class,
        CitizenReportEntity::class,
    ],
    version = 5,
    exportSchema = false,
)
abstract class AegisDatabase : RoomDatabase() {
    abstract fun aegisDao(): AegisDao

    companion object {
        @Volatile
        private var INSTANCE: AegisDatabase? = null

        private val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE outbox_messages ADD COLUMN peerAckReceived INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE outbox_messages ADD COLUMN peerAckFromDeviceId TEXT")
                db.execSQL("ALTER TABLE outbox_messages ADD COLUMN lastAttemptEpochMs INTEGER")
                db.execSQL("ALTER TABLE outbox_messages ADD COLUMN nextRetryEpochMs INTEGER")
                db.execSQL("ALTER TABLE outbox_messages ADD COLUMN serverAcceptedAtUtc TEXT")
                db.execSQL("UPDATE outbox_messages SET deliveryStatus = 'SAVED_LOCAL' WHERE deliveryStatus = 'QUEUED_LOCAL'")
                db.execSQL("UPDATE outbox_messages SET deliveryStatus = 'ACK_RECEIVED', peerAckReceived = 1 WHERE deliveryStatus = 'RELAYED_TO_PEER'")
                db.execSQL("UPDATE outbox_messages SET deliveryStatus = 'RETRY_PENDING' WHERE deliveryStatus = 'FAILED'")
            }
        }

        private val MIGRATION_2_3 = object : Migration(2, 3) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    """
                    CREATE TABLE IF NOT EXISTS alerts (
                        alertId TEXT NOT NULL PRIMARY KEY,
                        title TEXT NOT NULL,
                        description TEXT NOT NULL,
                        hazardType TEXT NOT NULL,
                        severity TEXT NOT NULL,
                        recordClassification TEXT NOT NULL,
                        affectedArea TEXT NOT NULL,
                        regionCode TEXT NOT NULL,
                        sourceName TEXT NOT NULL,
                        effectiveFromUtc TEXT NOT NULL,
                        effectiveUntilUtc TEXT NOT NULL,
                        hopCount INTEGER NOT NULL DEFAULT 0,
                        ttlHops INTEGER NOT NULL DEFAULT 5,
                        hopTraceCsv TEXT NOT NULL DEFAULT '',
                        signatureHmac TEXT NOT NULL,
                        deliveryStatus TEXT NOT NULL DEFAULT 'ALERT_STORED_LOCAL',
                        sourceChannel TEXT NOT NULL DEFAULT 'SERVER',
                        peerAckCount INTEGER NOT NULL DEFAULT 0,
                        receivedAtEpochMs INTEGER NOT NULL DEFAULT 0
                    )
                    """.trimIndent()
                )
            }
        }

        private val MIGRATION_3_4 = object : Migration(3, 4) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE alerts ADD COLUMN signatureEcdsa TEXT NOT NULL DEFAULT ''")
                db.execSQL("ALTER TABLE alerts ADD COLUMN cryptographicallyVerified INTEGER NOT NULL DEFAULT 0")
                db.execSQL(
                    """
                    CREATE TABLE IF NOT EXISTS citizen_reports (
                        incidentId TEXT NOT NULL PRIMARY KEY,
                        incidentType TEXT NOT NULL,
                        description TEXT NOT NULL,
                        latitude REAL NOT NULL,
                        longitude REAL NOT NULL,
                        severity TEXT NOT NULL,
                        priorityScore INTEGER NOT NULL,
                        serverStatus TEXT NOT NULL,
                        source TEXT NOT NULL,
                        assignedTeamSummary TEXT NOT NULL DEFAULT '',
                        createdAtUtc TEXT NOT NULL,
                        syncedAtEpochMs INTEGER NOT NULL DEFAULT 0
                    )
                    """.trimIndent()
                )
            }
        }

        private val MIGRATION_4_5 = object : Migration(4, 5) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE outbox_messages ADD COLUMN messageType TEXT NOT NULL DEFAULT 'SOS_REPORT'")
                db.execSQL("ALTER TABLE outbox_messages ADD COLUMN isSos INTEGER NOT NULL DEFAULT 1")
                db.execSQL("ALTER TABLE outbox_messages ADD COLUMN encryptedEnvelopeJson TEXT")
                db.execSQL("ALTER TABLE citizen_reports ADD COLUMN isSos INTEGER NOT NULL DEFAULT 0")
            }
        }

        fun getInstance(context: Context): AegisDatabase {
            return INSTANCE ?: synchronized(this) {
                INSTANCE ?: Room.databaseBuilder(
                    context.applicationContext,
                    AegisDatabase::class.java,
                    "aegis_offline_dtn.db",
                )
                    .addMigrations(MIGRATION_1_2, MIGRATION_2_3, MIGRATION_3_4, MIGRATION_4_5)
                    .build()
                    .also { INSTANCE = it }
            }
        }
    }
}
