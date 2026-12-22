package io.github.ypsokeys.android.domain

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/** Pump identity comes from the mylife database. */
internal const val IDENTITY_MYLIFE_DB = "mylife-db-v1"

/** Pump identity comes from CamAPS's `<SHA256(mac)>.pstore.xml` filename stem. */
internal const val IDENTITY_CAMAPS_PSTORE = "camaps-pstore-v1"

/** Pump identity comes from the caller. */
internal const val IDENTITY_EXPLICIT = "explicit"

internal const val CAMAPS_PREFERENCES = "*.pstore"
internal const val CAMAPS_PREFERENCES_PATH = "shared_prefs/*.pstore.xml"

data class IdentityConfig(val databasePath: String, val query: String)

data class ProfileFields(val sharedKey: String, val createdAt: String, val rebootCounter: String)

/** Where and how a source app stores the pump session. Matches `profiles.py`. */
data class SourceProfile(
    val id: String,
    val packageName: String,
    val preferences: String,
    val preferencesPath: String,
    val alias: String,
    val identity: String,
    val identityConfig: IdentityConfig?,
    val encoding: String,
    val fields: ProfileFields,
) {
    val isCamAps: Boolean get() = identity == IDENTITY_CAMAPS_PSTORE
}

object BuiltInProfiles {
    const val MYLIFE_ID = "mylife-maui-v1"
    const val CAMAPS_FX_MGDL_ID = "camaps-fx-mgdl-v1"
    const val CAMAPS_FX_MMOLL_ID = "camaps-fx-mmoll-v1"
    const val CAMAPS_FX_MMOLL_CA_ID = "camaps-fx-mmoll-ca-v1"
    const val CAMAPS_HX_MGDL_ID = "camaps-hx-mgdl-v1"
    const val CAMAPS_HX_MMOLL_ID = "camaps-hx-mmoll-v1"

    val ORDERED_IDS: List<String> = listOf(
        MYLIFE_ID,
        CAMAPS_FX_MGDL_ID,
        CAMAPS_FX_MMOLL_ID,
        CAMAPS_FX_MMOLL_CA_ID,
        CAMAPS_HX_MGDL_ID,
        CAMAPS_HX_MMOLL_ID,
    )
}

fun SourceProfile.toCanonicalJson(): String =
    buildJsonObject {
        put("id", id)
        put("package", packageName)
        put("preferences", preferences)
        put("preferences_path", preferencesPath)
        put("alias", alias)
        put("identity", identity)
        if (identityConfig == null) {
            put("identity_config", JsonNull)
        } else {
            putJsonObject("identity_config") {
                put("database_path", identityConfig.databasePath)
                put("query", identityConfig.query)
            }
        }
        put("encoding", encoding)
        putJsonObject("fields") {
            put("shared_key", fields.sharedKey)
            put("created_at", fields.createdAt)
            put("reboot_counter", fields.rebootCounter)
        }
    }.toDocumentText()

object SourceProfileParser {
    /**
     * The only identity query a profile may run, as in the desktop app: a profile must not be able
     * to run its own SQL. A unit test keeps it equal to `mylife-maui-v1.json`.
     */
    internal const val IDENTITY_QUERY =
        "SELECT d.SerialNumber, m.UUID FROM \"PATIENT.DEVICE\" d JOIN DEVICE_NAME_MAPPING m " +
            "ON m.DeviceId=d.DeviceId WHERE d.Active=1 AND m.Name LIKE 'YpsoPump_%'"

    private val PROFILE_KEYS = setOf(
        "id",
        "package",
        "preferences",
        "preferences_path",
        "alias",
        "identity",
        "identity_config",
        "encoding",
        "fields",
    )
    private val IDENTITY_CONFIG_KEYS = setOf("database_path", "query")
    private val FIELD_KEYS = setOf("shared_key", "created_at", "reboot_counter")
    private val ENCODINGS = setOf("hex", "base64")
    private val IDENTIFIER = Regex("[A-Za-z0-9_.-]{1,200}")
    private val RELATIVE_PATH = Regex("[A-Za-z0-9_./-]{1,300}")

    fun parse(jsonText: String): SourceProfile {
        val value = parseJsonObject(jsonText) ?: invalid()
        if (value.keys != PROFILE_KEYS) invalid()
        val identity = value["identity"].stringOrNull() ?: invalid()
        val preferences: String
        val preferencesPath: String
        val identityConfig: IdentityConfig?
        when (identity) {
            IDENTITY_CAMAPS_PSTORE -> {
                if (value["identity_config"] !is JsonNull) invalid()
                preferences = value["preferences"].stringOrNull()
                    ?.takeIf { it == CAMAPS_PREFERENCES } ?: invalid()
                preferencesPath = value["preferences_path"].stringOrNull()
                    ?.takeIf { it == CAMAPS_PREFERENCES_PATH } ?: invalid()
                identityConfig = null
            }
            IDENTITY_MYLIFE_DB -> {
                preferences = value["preferences"].identifier()
                preferencesPath = value["preferences_path"].relativePath()
                identityConfig = parseIdentityConfig(value["identity_config"])
            }
            IDENTITY_EXPLICIT -> {
                if (value["identity_config"] !is JsonNull) invalid()
                preferences = value["preferences"].identifier()
                preferencesPath = value["preferences_path"].relativePath()
                identityConfig = null
            }
            else -> invalid()
        }
        return SourceProfile(
            id = value["id"].identifier(),
            packageName = value["package"].identifier().takeIf(PACKAGE_NAME::matches) ?: invalid(),
            preferences = preferences,
            preferencesPath = preferencesPath,
            alias = value["alias"].identifier(),
            identity = identity,
            identityConfig = identityConfig,
            encoding = value["encoding"].stringOrNull()?.takeIf(ENCODINGS::contains) ?: invalid(),
            fields = parseFields(value["fields"]),
        )
    }

    private fun parseIdentityConfig(value: JsonElement?): IdentityConfig {
        if (value !is JsonObject || value.keys != IDENTITY_CONFIG_KEYS) invalid()
        if (value["query"].stringOrNull() != IDENTITY_QUERY) invalid()
        return IdentityConfig(value["database_path"].relativePath(), IDENTITY_QUERY)
    }

    private fun parseFields(value: JsonElement?): ProfileFields {
        if (value !is JsonObject || value.keys != FIELD_KEYS) invalid()
        val fields = ProfileFields(
            sharedKey = value["shared_key"].identifier(),
            createdAt = value["created_at"].identifier(),
            rebootCounter = value["reboot_counter"].identifier(),
        )
        if (setOf(fields.sharedKey, fields.createdAt, fields.rebootCounter).size != 3) invalid()
        return fields
    }

    private fun JsonElement?.identifier(): String =
        stringOrNull()?.takeIf(IDENTIFIER::matches) ?: invalid()

    private fun JsonElement?.relativePath(): String =
        stringOrNull()
            ?.takeIf { RELATIVE_PATH.matches(it) && !it.startsWith("/") && ".." !in it.split("/") }
            ?: invalid()

    private fun invalid(): Nothing = throw YpsoException(ErrorCode.INVALID_PROFILE)
}
