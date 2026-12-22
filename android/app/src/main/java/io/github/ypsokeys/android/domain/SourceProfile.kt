package io.github.ypsokeys.android.domain

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject

/** Pump identity comes from the mylife database. */
internal const val IDENTITY_MYLIFE_DB = "mylife-db-v1"

/** Pump identity comes from the caller. */
internal const val IDENTITY_EXPLICIT = "explicit"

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
)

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
        val identity = value["identity"].stringOrNull()
        return SourceProfile(
            id = value["id"].identifier(),
            packageName = value["package"].identifier().takeIf(PACKAGE_NAME::matches) ?: invalid(),
            preferences = value["preferences"].identifier(),
            preferencesPath = value["preferences_path"].relativePath(),
            alias = value["alias"].identifier(),
            identity = identity ?: invalid(),
            identityConfig = when (identity) {
                IDENTITY_MYLIFE_DB -> parseIdentityConfig(value["identity_config"])
                IDENTITY_EXPLICIT -> if (value["identity_config"] is JsonNull) null else invalid()
                else -> invalid()
            },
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
